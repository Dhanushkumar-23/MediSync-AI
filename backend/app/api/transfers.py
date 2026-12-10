"""Transfer Management API routes."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.security import (
    ROLE_FACILITY_ADMIN,
    ROLE_PHARMACIST,
    ROLE_SUPER_ADMIN,
    ROLE_SUPPLY_CHAIN_MANAGER,
)
from app.models.auth import User
from app.models.transfer import TransferItem, TransferRequest, TransferStatusHistory
from app.schemas.transfer import (
    TransferActionRequest,
    TransferApproveRequest,
    TransferCreateRequest,
    TransferHistoryOut,
    TransferItemOut,
    TransferOut,
    TransferRejectRequest,
)
from app.services.transfer_service import (
    approve_transfer_request,
    cancel_transfer_request,
    create_transfer_request,
    dispatch_transfer_request,
    receive_transfer_request,
    reject_transfer_request,
)

router = APIRouter(tags=["Transfer Management"])


def _to_transfer_out(tr: TransferRequest) -> TransferOut:
    return TransferOut(
        id=tr.id,
        transfer_code=tr.transfer_code,
        recommendation_id=tr.recommendation_id,
        source_facility_id=tr.source_facility_id,
        source_facility_name=tr.source_facility.name if tr.source_facility else str(tr.source_facility_id),
        source_facility_code=tr.source_facility.code if tr.source_facility else "",
        destination_facility_id=tr.destination_facility_id,
        destination_facility_name=tr.destination_facility.name if tr.destination_facility else str(tr.destination_facility_id),
        destination_facility_code=tr.destination_facility.code if tr.destination_facility else "",
        status=tr.status,
        priority=tr.priority,
        distance_km=tr.distance_km,
        estimated_travel_hours=tr.estimated_travel_hours,
        estimated_transport_cost=float(tr.estimated_transport_cost) if tr.estimated_transport_cost is not None else None,
        requested_by_name=tr.requested_by.full_name if tr.requested_by else None,
        approved_by_name=tr.approved_by.full_name if tr.approved_by else None,
        rejection_reason=tr.rejection_reason,
        notes=tr.notes,
        expected_arrival_at=tr.expected_arrival_at,
        dispatched_at=tr.dispatched_at,
        received_at=tr.received_at,
        created_at=tr.created_at,
        items=[
            TransferItemOut(
                id=i.id,
                medicine_id=i.medicine_id,
                medicine_name=i.medicine.generic_name if i.medicine else str(i.medicine_id),
                generic_code=i.medicine.generic_code if i.medicine else "",
                batch_id=i.batch_id,
                batch_number=i.batch.batch_number if i.batch else str(i.batch_id),
                expiry_date=i.batch.expiry_date,
                requested_quantity=i.requested_quantity,
                approved_quantity=i.approved_quantity,
                dispatched_quantity=i.dispatched_quantity,
                received_quantity=i.received_quantity,
            )
            for i in tr.items
        ],
        status_history=[
            TransferHistoryOut(
                id=h.id,
                from_status=h.from_status,
                to_status=h.to_status,
                changed_by_name=h.changed_by.full_name if h.changed_by else "System",
                comment=h.comment,
                created_at=h.created_at,
            )
            for h in tr.status_history
        ],
    )


@router.get("/transfers", response_model=List[TransferOut])
def list_transfers(
    facility_id: Optional[int] = None,
    status: Optional[str] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(TransferRequest).options(
        joinedload(TransferRequest.source_facility),
        joinedload(TransferRequest.destination_facility),
        joinedload(TransferRequest.requested_by),
        joinedload(TransferRequest.approved_by),
        joinedload(TransferRequest.items).joinedload(TransferItem.medicine),
        joinedload(TransferRequest.items).joinedload(TransferItem.batch),
        joinedload(TransferRequest.status_history).joinedload(TransferStatusHistory.changed_by),
    )
    if facility_id:
        q = q.filter(
            (TransferRequest.source_facility_id == facility_id)
            | (TransferRequest.destination_facility_id == facility_id)
        )
    if status:
        q = q.filter(TransferRequest.status == status)
    rows = q.order_by(TransferRequest.created_at.desc(), TransferRequest.id.desc()).all()
    return [_to_transfer_out(r) for r in rows]


@router.get("/transfers/{transfer_id}", response_model=TransferOut)
def get_transfer(
    transfer_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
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
    return _to_transfer_out(tr)


@router.post("/transfers", response_model=TransferOut, status_code=201)
def api_create_transfer(
    payload: TransferCreateRequest,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    tr = create_transfer_request(db, payload=payload, user_id=current_user.id)
    return _to_transfer_out(tr)


@router.post("/transfers/{transfer_id}/approve", response_model=TransferOut)
def api_approve_transfer(
    transfer_id: int,
    payload: Optional[TransferApproveRequest] = None,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    tr = approve_transfer_request(db, transfer_id=transfer_id, payload=payload, user_id=current_user.id)
    return _to_transfer_out(tr)


@router.post("/transfers/{transfer_id}/reject", response_model=TransferOut)
def api_reject_transfer(
    transfer_id: int,
    payload: TransferRejectRequest,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    tr = reject_transfer_request(db, transfer_id=transfer_id, reason=payload.reason, user_id=current_user.id)
    return _to_transfer_out(tr)


@router.post("/transfers/{transfer_id}/dispatch", response_model=TransferOut)
def api_dispatch_transfer(
    transfer_id: int,
    payload: Optional[TransferActionRequest] = None,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    tr = dispatch_transfer_request(
        db,
        transfer_id=transfer_id,
        comment=payload.comment if payload else None,
        user_id=current_user.id,
    )
    return _to_transfer_out(tr)


@router.post("/transfers/{transfer_id}/receive", response_model=TransferOut)
def api_receive_transfer(
    transfer_id: int,
    payload: Optional[TransferActionRequest] = None,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    tr = receive_transfer_request(
        db,
        transfer_id=transfer_id,
        comment=payload.comment if payload else None,
        user_id=current_user.id,
    )
    return _to_transfer_out(tr)


@router.post("/transfers/{transfer_id}/cancel", response_model=TransferOut)
def api_cancel_transfer(
    transfer_id: int,
    payload: Optional[TransferActionRequest] = None,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    tr = cancel_transfer_request(
        db,
        transfer_id=transfer_id,
        reason=payload.comment if payload else None,
        user_id=current_user.id,
    )
    return _to_transfer_out(tr)
