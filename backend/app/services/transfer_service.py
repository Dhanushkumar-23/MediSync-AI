"""Atomic Transfer Workflow Service: Create, Approve, Reject, Dispatch, Receive, Cancel."""
from datetime import date, datetime, timedelta, timezone
import math
from typing import Optional
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.forecasting.engine import run_stockout_predictions
from app.analytics.expiry import run_expiry_intelligence
from app.models.facility import Facility, FacilityTransportDetail
from app.models.intelligence import RedistributionRecommendation
from app.models.inventory import InventoryBatch, InventoryTransaction
from app.models.medicine import Medicine
from app.models.transfer import TransferItem, TransferRequest, TransferStatusHistory
from app.schemas.transfer import (
    TransferApproveRequest,
    TransferCreateRequest,
)
from app.services.audit import create_notification, log_audit
from app.services.inventory_service import (
    receive_stock,
    reserve_or_release_batch,
    sync_expired_batches,
)


def _generate_transfer_code() -> str:
    return f"TRF-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"


def create_transfer_request(
    db: Session,
    *,
    payload: TransferCreateRequest,
    user_id: int,
) -> TransferRequest:
    """Create a pending_approval transfer proposal with duplicate & stock validation."""
    today = date.today()
    sync_expired_batches(db, today)

    if payload.source_facility_id == payload.destination_facility_id:
        raise HTTPException(status_code=400, detail="Source and destination facilities must be different.")

    src = db.query(Facility).filter(Facility.id == payload.source_facility_id, Facility.is_active == True).first()
    dst = db.query(Facility).filter(Facility.id == payload.destination_facility_id, Facility.is_active == True).first()
    if not src or not dst:
        raise HTTPException(status_code=404, detail="Source or destination facility not found or inactive.")

    if payload.recommendation_id is not None:
        rec = db.query(RedistributionRecommendation).filter(
            RedistributionRecommendation.id == payload.recommendation_id
        ).first()
        if not rec:
            raise HTTPException(status_code=404, detail="Redistribution recommendation not found.")
        existing_for_rec = (
            db.query(TransferRequest)
            .filter(
                TransferRequest.recommendation_id == payload.recommendation_id,
                TransferRequest.status.in_(["pending_approval", "approved", "dispatched", "in_transit", "received"]),
            )
            .first()
        )
        if existing_for_rec:
            raise HTTPException(
                status_code=409,
                detail=f"A transfer ({existing_for_rec.transfer_code}) already exists for this recommendation.",
            )

    transport = (
        db.query(FacilityTransportDetail)
        .filter(
            FacilityTransportDetail.from_facility_id == payload.source_facility_id,
            FacilityTransportDetail.to_facility_id == payload.destination_facility_id,
            FacilityTransportDetail.is_active == True,
        )
        .first()
    )

    if transport and transport.estimated_travel_hours > transport.max_travel_hours_allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Route travel time ({transport.estimated_travel_hours}h) exceeds maximum allowed ({transport.max_travel_hours_allowed}h).",
        )

    total_qty = 0
    for item_in in payload.items:
        batch = db.query(InventoryBatch).filter(InventoryBatch.id == item_in.batch_id).first()
        if not batch or batch.facility_id != payload.source_facility_id or batch.medicine_id != item_in.medicine_id:
            raise HTTPException(status_code=400, detail=f"Batch {item_in.batch_id} does not belong to source facility/medicine.")
        if batch.status != "active" or batch.expiry_date < today:
            raise HTTPException(status_code=400, detail=f"Batch {batch.batch_number} is expired or inactive and cannot be transferred.")
        if transport:
            transit_days = math.ceil(transport.estimated_travel_hours / 24.0)
            if (batch.expiry_date - today).days <= transit_days:
                raise HTTPException(
                    status_code=400,
                    detail=f"Batch {batch.batch_number} expires before or upon simulated arrival ({transit_days}d transit).",
                )

        med = db.query(Medicine).filter(Medicine.id == item_in.medicine_id).first()
        if med and med.storage_requirement in {"cold_chain_2_8c", "frozen"} and transport and not transport.cold_chain_supported:
            raise HTTPException(
                status_code=400,
                detail=f"Route between {src.name} and {dst.name} does not support cold-chain transport for {med.generic_name}.",
            )

        # Prevent duplicate active transfer on same route + batch
        dup = (
            db.query(TransferRequest)
            .join(TransferItem, TransferItem.transfer_request_id == TransferRequest.id)
            .filter(
                TransferRequest.source_facility_id == payload.source_facility_id,
                TransferRequest.destination_facility_id == payload.destination_facility_id,
                TransferItem.batch_id == item_in.batch_id,
                TransferRequest.status.in_(["pending_approval", "approved", "dispatched", "in_transit"]),
            )
            .first()
        )
        if dup:
            raise HTTPException(
                status_code=409,
                detail=f"Active transfer {dup.transfer_code} already exists for batch {batch.batch_number} on this route.",
            )

        if batch.usable_available_quantity < item_in.requested_quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Requested quantity ({item_in.requested_quantity}) exceeds usable transferable stock ({batch.usable_available_quantity}) on batch {batch.batch_number}.",
            )
        total_qty += item_in.requested_quantity

    est_cost = (
        round(float(transport.fixed_dispatch_cost) + total_qty * float(transport.transport_cost_per_unit), 2)
        if transport
        else None
    )

    tr = TransferRequest(
        transfer_code=_generate_transfer_code(),
        recommendation_id=payload.recommendation_id,
        source_facility_id=payload.source_facility_id,
        destination_facility_id=payload.destination_facility_id,
        status="pending_approval",
        priority=payload.priority,
        distance_km=transport.distance_km if transport else None,
        estimated_travel_hours=transport.estimated_travel_hours if transport else None,
        estimated_transport_cost=est_cost,
        requested_by_id=user_id,
        notes=payload.notes,
    )
    db.add(tr)
    db.flush()

    for item_in in payload.items:
        db.add(
            TransferItem(
                transfer_request_id=tr.id,
                medicine_id=item_in.medicine_id,
                batch_id=item_in.batch_id,
                requested_quantity=item_in.requested_quantity,
            )
        )

    db.add(
        TransferStatusHistory(
            transfer_request_id=tr.id,
            from_status="recommended" if payload.recommendation_id else None,
            to_status="pending_approval",
            changed_by_id=user_id,
            comment=payload.notes or "Transfer proposal submitted for authorization.",
        )
    )

    if payload.recommendation_id is not None:
        rec = db.query(RedistributionRecommendation).filter(RedistributionRecommendation.id == payload.recommendation_id).first()
        if rec:
            rec.status = "pending_approval"

    create_notification(
        db,
        title=f"Transfer Proposal Created: {tr.transfer_code}",
        message=f"Proposal from {src.name} to {dst.name} ({total_qty} units) awaiting approval.",
        severity="info",
        category="transfer",
        facility_id=dst.id,
        link="/transfers",
    )
    log_audit(
        db,
        user_id=user_id,
        action="transfer_created",
        entity_type="transfer_request",
        entity_id=tr.id,
        facility_id=src.id,
        details={"transfer_code": tr.transfer_code, "destination_facility_id": dst.id, "total_qty": total_qty},
    )
    db.commit()
    return _load_transfer(db, tr.id)


def approve_transfer_request(
    db: Session,
    *,
    transfer_id: int,
    payload: Optional[TransferApproveRequest],
    user_id: int,
) -> TransferRequest:
    """Atomically approve transfer and reserve stock on source batch(es)."""
    tr = _load_transfer(db, transfer_id)
    if tr.status != "pending_approval":
        raise HTTPException(status_code=400, detail=f"Cannot approve transfer in status '{tr.status}'.")

    override_map = {it.item_id: it.approved_quantity for it in (payload.items or [])} if payload else {}

    for item in tr.items:
        qty_to_approve = override_map.get(item.id, item.requested_quantity)
        if qty_to_approve <= 0:
            raise HTTPException(status_code=400, detail="Approved quantity must be positive.")
        if qty_to_approve > item.requested_quantity:
            raise HTTPException(status_code=400, detail="Approved quantity cannot exceed requested quantity.")
        item.approved_quantity = qty_to_approve

        # Reserve stock atomically on source batch
        reserve_or_release_batch(
            db,
            batch_id=item.batch_id,
            quantity=qty_to_approve,
            action="reserve",
            notes=f"Reserved for approved transfer {tr.transfer_code}",
            user_id=user_id,
            reference_type="transfer_approval",
            reference_id=tr.id,
        )

    tr.status = "approved"
    tr.approved_by_id = user_id
    if tr.estimated_travel_hours:
        tr.expected_arrival_at = datetime.now(timezone.utc) + timedelta(hours=tr.estimated_travel_hours)

    if tr.recommendation_id:
        rec = db.query(RedistributionRecommendation).filter(RedistributionRecommendation.id == tr.recommendation_id).first()
        if rec:
            rec.status = "approved"

    db.add(
        TransferStatusHistory(
            transfer_request_id=tr.id,
            from_status="pending_approval",
            to_status="approved",
            changed_by_id=user_id,
            comment=(payload.comment if payload and payload.comment else "Transfer approved and source batch stock reserved."),
        )
    )
    log_audit(
        db,
        user_id=user_id,
        action="transfer_approved",
        entity_type="transfer_request",
        entity_id=tr.id,
        facility_id=tr.source_facility_id,
        details={"transfer_code": tr.transfer_code},
    )
    db.commit()
    return _load_transfer(db, tr.id)


def reject_transfer_request(
    db: Session,
    *,
    transfer_id: int,
    reason: str,
    user_id: int,
) -> TransferRequest:
    tr = _load_transfer(db, transfer_id)
    if tr.status not in {"pending_approval", "approved"}:
        raise HTTPException(status_code=400, detail=f"Cannot reject transfer in status '{tr.status}'.")

    prev_status = tr.status
    # Release reservations if it was already approved
    if prev_status == "approved":
        for item in tr.items:
            if item.approved_quantity:
                reserve_or_release_batch(
                    db,
                    batch_id=item.batch_id,
                    quantity=item.approved_quantity,
                    action="release",
                    notes=f"Released due to rejection of {tr.transfer_code}",
                    user_id=user_id,
                    reference_type="transfer_rejection",
                    reference_id=tr.id,
                )

    tr.status = "rejected"
    tr.rejection_reason = reason
    if tr.recommendation_id:
        rec = db.query(RedistributionRecommendation).filter(RedistributionRecommendation.id == tr.recommendation_id).first()
        if rec:
            rec.status = "rejected"

    db.add(
        TransferStatusHistory(
            transfer_request_id=tr.id,
            from_status=prev_status,
            to_status="rejected",
            changed_by_id=user_id,
            comment=reason,
        )
    )
    log_audit(
        db,
        user_id=user_id,
        action="transfer_rejected",
        entity_type="transfer_request",
        entity_id=tr.id,
        facility_id=tr.source_facility_id,
        details={"transfer_code": tr.transfer_code, "reason": reason},
    )
    db.commit()
    return _load_transfer(db, tr.id)


def cancel_transfer_request(
    db: Session,
    *,
    transfer_id: int,
    reason: Optional[str],
    user_id: int,
) -> TransferRequest:
    """Cancel a pending or approved transfer request and release any reserved stock."""
    tr = _load_transfer(db, transfer_id)
    if tr.status not in {"pending_approval", "approved"}:
        raise HTTPException(
            status_code=400,
            detail=f"Only 'pending_approval' or 'approved' transfers can be cancelled (current: '{tr.status}').",
        )

    prev_status = tr.status
    if prev_status == "approved":
        for item in tr.items:
            if item.approved_quantity:
                reserve_or_release_batch(
                    db,
                    batch_id=item.batch_id,
                    quantity=item.approved_quantity,
                    action="release",
                    notes=f"Released due to cancellation of {tr.transfer_code}",
                    user_id=user_id,
                    reference_type="transfer_cancellation",
                    reference_id=tr.id,
                )

    tr.status = "cancelled"
    tr.rejection_reason = reason or "Cancelled by authorized user."
    if tr.recommendation_id:
        rec = db.query(RedistributionRecommendation).filter(RedistributionRecommendation.id == tr.recommendation_id).first()
        if rec:
            rec.status = "cancelled"

    db.add(
        TransferStatusHistory(
            transfer_request_id=tr.id,
            from_status=prev_status,
            to_status="cancelled",
            changed_by_id=user_id,
            comment=reason or "Transfer request cancelled.",
        )
    )
    log_audit(
        db,
        user_id=user_id,
        action="transfer_cancelled",
        entity_type="transfer_request",
        entity_id=tr.id,
        facility_id=tr.source_facility_id,
        details={"transfer_code": tr.transfer_code, "reason": reason or ""},
    )
    db.commit()
    return _load_transfer(db, tr.id)


def dispatch_transfer_request(
    db: Session,
    *,
    transfer_id: int,
    comment: Optional[str],
    user_id: int,
) -> TransferRequest:
    """Simulate dispatch: deduct reserved stock from source batch atomically and mark in_transit."""
    today = date.today()
    sync_expired_batches(db, today)
    tr = _load_transfer(db, transfer_id)
    if tr.status != "approved":
        raise HTTPException(status_code=400, detail=f"Transfer must be 'approved' before dispatch (current: '{tr.status}').")

    for item in tr.items:
        batch = db.query(InventoryBatch).filter(InventoryBatch.id == item.batch_id).first()
        qty = item.approved_quantity or item.requested_quantity
        if not batch or batch.status != "active" or batch.expiry_date < today:
            raise HTTPException(status_code=400, detail=f"Batch {batch.batch_number if batch else item.batch_id} is expired or inactive.")
        if batch.current_quantity < qty or batch.reserved_quantity < qty:
            raise HTTPException(status_code=400, detail=f"Insufficient reserved stock on batch {batch.batch_number} for dispatch.")

        qty_before = batch.current_quantity
        batch.reserved_quantity -= qty
        batch.current_quantity -= qty
        if batch.current_quantity == 0 and batch.reserved_quantity == 0:
            batch.status = "depleted"
        item.dispatched_quantity = qty

        db.add(
            InventoryTransaction(
                batch_id=batch.id,
                facility_id=tr.source_facility_id,
                medicine_id=item.medicine_id,
                transaction_type="transfer_out",
                quantity_delta=-qty,
                reserved_delta=-qty,
                quantity_before=qty_before,
                quantity_after=batch.current_quantity,
                reference_type="transfer_dispatch",
                reference_id=tr.id,
                notes=f"Simulated dispatch for {tr.transfer_code} to facility #{tr.destination_facility_id}",
                performed_by_id=user_id,
            )
        )

    now_ts = datetime.now(timezone.utc)
    tr.status = "in_transit"
    tr.dispatched_at = now_ts
    if tr.estimated_travel_hours:
        tr.expected_arrival_at = now_ts + timedelta(hours=tr.estimated_travel_hours)

    if tr.recommendation_id:
        rec = db.query(RedistributionRecommendation).filter(RedistributionRecommendation.id == tr.recommendation_id).first()
        if rec:
            rec.status = "dispatched"

    db.add(
        TransferStatusHistory(
            transfer_request_id=tr.id,
            from_status="approved",
            to_status="in_transit",
            changed_by_id=user_id,
            comment=comment or "Simulated dispatch executed; stock deducted from source facility and marked in transit.",
        )
    )
    log_audit(
        db,
        user_id=user_id,
        action="transfer_dispatched",
        entity_type="transfer_request",
        entity_id=tr.id,
        facility_id=tr.source_facility_id,
        details={"transfer_code": tr.transfer_code},
    )
    db.commit()
    return _load_transfer(db, tr.id)


def receive_transfer_request(
    db: Session,
    *,
    transfer_id: int,
    comment: Optional[str],
    user_id: int,
) -> TransferRequest:
    """Confirm receipt at destination facility, create/update destination batch, and refresh predictions."""
    tr = _load_transfer(db, transfer_id)
    if tr.status not in {"dispatched", "in_transit"}:
        raise HTTPException(status_code=400, detail=f"Transfer must be dispatched/in_transit before receipt (current: '{tr.status}').")

    prev_status = tr.status
    affected_meds = set()

    for item in tr.items:
        src_batch = db.query(InventoryBatch).filter(InventoryBatch.id == item.batch_id).first()
        qty = item.dispatched_quantity or item.approved_quantity or item.requested_quantity
        item.received_quantity = qty
        affected_meds.add(item.medicine_id)

        dest_batch_num = f"{src_batch.batch_number}-T{tr.id}"
        receive_stock(
            db,
            facility_id=tr.destination_facility_id,
            medicine_id=item.medicine_id,
            batch_number=dest_batch_num,
            quantity=qty,
            manufacturing_date=src_batch.manufacturing_date,
            expiry_date=src_batch.expiry_date,
            received_date=date.today(),
            supplier_id=src_batch.supplier_id,
            storage_condition=src_batch.storage_condition,
            unit_cost=float(src_batch.unit_cost),
            notes=f"Received via simulated transfer {tr.transfer_code} from facility #{tr.source_facility_id}",
            user_id=user_id,
            reference_type="transfer_in",
            reference_id=tr.id,
        )

    tr.status = "received"
    tr.received_at = datetime.now(timezone.utc)

    if tr.recommendation_id:
        rec = db.query(RedistributionRecommendation).filter(RedistributionRecommendation.id == tr.recommendation_id).first()
        if rec:
            rec.status = "completed"

    db.add(
        TransferStatusHistory(
            transfer_request_id=tr.id,
            from_status=prev_status,
            to_status="received",
            changed_by_id=user_id,
            comment=comment or "Receipt confirmed at destination facility; inventory and risk predictions updated.",
        )
    )

    create_notification(
        db,
        title=f"Transfer Completed: {tr.transfer_code}",
        message=f"Inventory received at destination facility; shortage risk recalculated.",
        severity="info",
        category="transfer",
        facility_id=tr.destination_facility_id,
        link="/predictions",
    )
    log_audit(
        db,
        user_id=user_id,
        action="transfer_received",
        entity_type="transfer_request",
        entity_id=tr.id,
        facility_id=tr.destination_facility_id,
        details={"transfer_code": tr.transfer_code},
    )

    # Refresh predictions and expiry intelligence for affected facilities & medicines
    for med_id in affected_meds:
        run_stockout_predictions(db, facility_id=tr.source_facility_id, medicine_id=med_id)
        run_stockout_predictions(db, facility_id=tr.destination_facility_id, medicine_id=med_id)
        run_expiry_intelligence(db, facility_id=tr.source_facility_id, medicine_id=med_id)
        run_expiry_intelligence(db, facility_id=tr.destination_facility_id, medicine_id=med_id)

    db.commit()
    return _load_transfer(db, tr.id)


def _load_transfer(db: Session, transfer_id: int) -> TransferRequest:
    tr = (
        db.query(TransferRequest)
        .options(
            joinedload(TransferRequest.source_facility),
            joinedload(TransferRequest.destination_facility),
            joinedload(TransferRequest.requested_by),
            joinedload(TransferRequest.approved_by),
            joinedload(TransferRequest.items).joinedload(TransferItem.medicine),
            joinedload(TransferRequest.items).joinedload(TransferItem.batch),
            joinedload(TransferRequest.status_history).joinedload(TransferStatusHistory.changed_by),
        )
        .filter(TransferRequest.id == transfer_id)
        .first()
    )
    if not tr:
        raise HTTPException(status_code=404, detail="Transfer request not found.")
    return tr
