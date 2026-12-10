"""Inventory & Batch Management API routes."""
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.analytics.expiry import run_expiry_intelligence
from app.core.database import get_db
from app.core.deps import assert_facility_access, get_current_user, require_roles
from app.core.security import ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPER_ADMIN
from app.forecasting.engine import run_stockout_predictions
from app.models.auth import User
from app.models.facility import Facility
from app.models.inventory import InventoryBatch, InventoryTransaction
from app.models.medicine import Medicine
from app.schemas.inventory import (
    BatchOut,
    InventoryTransactionOut,
    PaginatedBatches,
    StockAdjustRequest,
    StockConsumeRequest,
    StockReceiveRequest,
    StockReserveRequest,
)
from app.services.inventory_service import (
    adjust_batch_stock,
    consume_stock_fefo,
    receive_stock,
    reserve_or_release_batch,
    sync_expired_batches,
)

router = APIRouter(tags=["Inventory & Batches"])


def _to_batch_out(b: InventoryBatch) -> BatchOut:
    today = date.today()
    return BatchOut(
        id=b.id,
        medicine_id=b.medicine_id,
        facility_id=b.facility_id,
        batch_number=b.batch_number,
        initial_quantity=b.initial_quantity,
        current_quantity=b.current_quantity,
        reserved_quantity=b.reserved_quantity,
        usable_available_quantity=b.usable_available_quantity,
        received_date=b.received_date,
        manufacturing_date=b.manufacturing_date,
        expiry_date=b.expiry_date,
        supplier_id=b.supplier_id,
        storage_condition=b.storage_condition,
        unit_cost=float(b.unit_cost),
        status=b.status,
        medicine_name=b.medicine.generic_name if b.medicine else None,
        medicine_generic_code=b.medicine.generic_code if b.medicine else None,
        medicine_strength=b.medicine.strength if b.medicine else None,
        medicine_dosage_form=b.medicine.dosage_form if b.medicine else None,
        medicine_criticality=b.medicine.criticality if b.medicine else None,
        facility_name=b.facility.name if b.facility else None,
        facility_code=b.facility.code if b.facility else None,
        supplier_name=b.supplier.name if b.supplier else None,
        days_until_expiry=(b.expiry_date - today).days,
    )


@router.get("/inventory", response_model=PaginatedBatches)
def list_inventory(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    status: Optional[str] = None,
    expiring_within_days: Optional[int] = None,
    search: Optional[str] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = date.today()
    sync_expired_batches(db, today)
    q = db.query(InventoryBatch).options(
        joinedload(InventoryBatch.medicine),
        joinedload(InventoryBatch.facility),
        joinedload(InventoryBatch.supplier),
    )
    if facility_id:
        q = q.filter(InventoryBatch.facility_id == facility_id)
    if medicine_id:
        q = q.filter(InventoryBatch.medicine_id == medicine_id)
    if status:
        q = q.filter(InventoryBatch.status == status)
    if expiring_within_days is not None:
        from datetime import timedelta
        q = q.filter(InventoryBatch.expiry_date <= today + timedelta(days=expiring_within_days))
    if search:
        like = f"%{search.strip()}%"
        q = q.join(InventoryBatch.medicine).join(InventoryBatch.facility).filter(
            (InventoryBatch.batch_number.ilike(like))
            | (Medicine.generic_name.ilike(like))
            | (Medicine.brand_name.ilike(like))
            | (Medicine.generic_code.ilike(like))
            | (Facility.name.ilike(like))
            | (Facility.code.ilike(like))
        )

    total = q.count()
    batches = (
        q.order_by(InventoryBatch.expiry_date.asc(), InventoryBatch.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return PaginatedBatches(
        items=[_to_batch_out(b) for b in batches],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/inventory/facility/{facility_id}", response_model=List[BatchOut])
def get_facility_inventory(
    facility_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sync_expired_batches(db)
    batches = (
        db.query(InventoryBatch)
        .options(
            joinedload(InventoryBatch.medicine),
            joinedload(InventoryBatch.facility),
            joinedload(InventoryBatch.supplier),
        )
        .filter(InventoryBatch.facility_id == facility_id)
        .order_by(InventoryBatch.expiry_date.asc())
        .all()
    )
    return [_to_batch_out(b) for b in batches]


@router.get("/inventory/batches/{batch_id}", response_model=BatchOut)
def get_batch_detail(
    batch_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    b = (
        db.query(InventoryBatch)
        .options(
            joinedload(InventoryBatch.medicine),
            joinedload(InventoryBatch.facility),
            joinedload(InventoryBatch.supplier),
        )
        .filter(InventoryBatch.id == batch_id)
        .first()
    )
    if not b:
        raise HTTPException(status_code=404, detail="Batch not found.")
    return _to_batch_out(b)


@router.get("/inventory/transactions", response_model=List[InventoryTransactionOut])
def list_inventory_transactions(
    batch_id: Optional[int] = None,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    limit: int = Query(100, ge=1, le=500),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(InventoryTransaction).options(
        joinedload(InventoryTransaction.batch),
        joinedload(InventoryTransaction.facility),
        joinedload(InventoryTransaction.medicine),
        joinedload(InventoryTransaction.performed_by),
    )
    if batch_id:
        q = q.filter(InventoryTransaction.batch_id == batch_id)
    if facility_id:
        q = q.filter(InventoryTransaction.facility_id == facility_id)
    if medicine_id:
        q = q.filter(InventoryTransaction.medicine_id == medicine_id)
    rows = q.order_by(InventoryTransaction.created_at.desc(), InventoryTransaction.id.desc()).limit(limit).all()
    return [
        InventoryTransactionOut(
            id=r.id,
            batch_id=r.batch_id,
            facility_id=r.facility_id,
            medicine_id=r.medicine_id,
            transaction_type=r.transaction_type,
            quantity_delta=r.quantity_delta,
            reserved_delta=r.reserved_delta,
            quantity_before=r.quantity_before,
            quantity_after=r.quantity_after,
            reference_type=r.reference_type,
            reference_id=r.reference_id,
            notes=r.notes,
            performed_by_name=r.performed_by.full_name if r.performed_by else "System",
            batch_number=r.batch.batch_number if r.batch else None,
            facility_name=r.facility.name if r.facility else None,
            medicine_name=r.medicine.generic_name if r.medicine else None,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/inventory/receive", response_model=BatchOut, status_code=201)
def api_receive_stock(
    payload: StockReceiveRequest,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST])),
    db: Session = Depends(get_db),
):
    assert_facility_access(current_user, payload.facility_id, write=True)
    batch = receive_stock(
        db,
        facility_id=payload.facility_id,
        medicine_id=payload.medicine_id,
        batch_number=payload.batch_number,
        quantity=payload.quantity,
        manufacturing_date=payload.manufacturing_date,
        expiry_date=payload.expiry_date,
        received_date=payload.received_date,
        supplier_id=payload.supplier_id,
        storage_condition=payload.storage_condition,
        unit_cost=payload.unit_cost,
        notes=payload.notes,
        user_id=current_user.id,
    )
    run_stockout_predictions(db, facility_id=payload.facility_id, medicine_id=payload.medicine_id)
    run_expiry_intelligence(db, facility_id=payload.facility_id, medicine_id=payload.medicine_id)
    db.commit()
    return get_batch_detail(batch.id, current_user, db)


@router.post("/inventory/consume")
def api_consume_stock(
    payload: StockConsumeRequest,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST])),
    db: Session = Depends(get_db),
):
    assert_facility_access(current_user, payload.facility_id, write=True)
    txs = consume_stock_fefo(
        db,
        facility_id=payload.facility_id,
        medicine_id=payload.medicine_id,
        quantity=payload.quantity,
        batch_id=payload.batch_id,
        consumption_date=payload.consumption_date,
        notes=payload.notes,
        user_id=current_user.id,
    )
    run_stockout_predictions(db, facility_id=payload.facility_id, medicine_id=payload.medicine_id)
    run_expiry_intelligence(db, facility_id=payload.facility_id, medicine_id=payload.medicine_id)
    db.commit()
    return {
        "message": f"Consumed {payload.quantity} units via FEFO across {len(txs)} batch(es).",
        "transactions_created": len(txs),
    }


@router.post("/inventory/adjust", response_model=BatchOut)
def api_adjust_stock(
    payload: StockAdjustRequest,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST])),
    db: Session = Depends(get_db),
):
    batch_existing = db.query(InventoryBatch).filter(InventoryBatch.id == payload.batch_id).first()
    if not batch_existing:
        raise HTTPException(status_code=404, detail="Batch not found.")
    assert_facility_access(current_user, batch_existing.facility_id, write=True)
    batch = adjust_batch_stock(
        db,
        batch_id=payload.batch_id,
        quantity_delta=payload.quantity_delta,
        reason=payload.reason,
        user_id=current_user.id,
    )
    run_stockout_predictions(db, facility_id=batch.facility_id, medicine_id=batch.medicine_id)
    run_expiry_intelligence(db, facility_id=batch.facility_id, medicine_id=batch.medicine_id)
    db.commit()
    return get_batch_detail(batch.id, current_user, db)


@router.post("/inventory/reserve", response_model=BatchOut)
def api_reserve_stock(
    payload: StockReserveRequest,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST])),
    db: Session = Depends(get_db),
):
    batch_existing = db.query(InventoryBatch).filter(InventoryBatch.id == payload.batch_id).first()
    if not batch_existing:
        raise HTTPException(status_code=404, detail="Batch not found.")
    assert_facility_access(current_user, batch_existing.facility_id, write=True)
    batch = reserve_or_release_batch(
        db,
        batch_id=payload.batch_id,
        quantity=payload.quantity,
        action=payload.action,
        notes=payload.notes,
        user_id=current_user.id,
    )
    run_stockout_predictions(db, facility_id=batch.facility_id, medicine_id=batch.medicine_id)
    db.commit()
    return get_batch_detail(batch.id, current_user, db)


@router.put("/inventory/batches/{batch_id}/status", response_model=BatchOut)
def api_update_batch_status(
    batch_id: int,
    new_status: str = Query(..., pattern="^(active|quarantined|recalled)$"),
    reason: Optional[str] = Query(None, max_length=255),
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST])),
    db: Session = Depends(get_db),
):
    from app.services.audit import log_audit
    today = date.today()
    batch = db.query(InventoryBatch).filter(InventoryBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found.")
    assert_facility_access(current_user, batch.facility_id, write=True)
    if batch.status == "expired" or batch.expiry_date < today:
        raise HTTPException(status_code=400, detail="Expired batches cannot be reactivated or changed.")
    if batch.reserved_quantity > 0 and new_status in {"quarantined", "recalled"}:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot set status to '{new_status}' while {batch.reserved_quantity} units are reserved.",
        )
    old_status = batch.status
    batch.status = new_status
    log_audit(
        db,
        user_id=current_user.id,
        action="batch_status_updated",
        entity_type="inventory_batch",
        entity_id=batch.id,
        facility_id=batch.facility_id,
        details={"old_status": old_status, "new_status": new_status, "reason": reason or ""},
    )
    run_stockout_predictions(db, facility_id=batch.facility_id, medicine_id=batch.medicine_id)
    run_expiry_intelligence(db, facility_id=batch.facility_id, medicine_id=batch.medicine_id)
    db.commit()
    return get_batch_detail(batch.id, current_user, db)
