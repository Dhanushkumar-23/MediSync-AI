"""Inventory & Batch business logic: FEFO consumption, receipts, reservations, adjustments."""
from datetime import date
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.facility import Facility
from app.models.inventory import ConsumptionRecord, InventoryBatch, InventoryTransaction
from app.models.medicine import Medicine
from app.services.audit import create_notification, log_audit


def sync_expired_batches(db: Session, today: Optional[date] = None) -> int:
    """Mark any active batches whose expiry_date has passed as 'expired'."""
    ref_date = today or date.today()
    expired = (
        db.query(InventoryBatch)
        .filter(InventoryBatch.status == "active", InventoryBatch.expiry_date < ref_date)
        .all()
    )
    for b in expired:
        b.status = "expired"
    if expired:
        db.flush()
    return len(expired)


def get_facility_medicine_usable_stock(
    db: Session, facility_id: int, medicine_id: int, today: Optional[date] = None
) -> int:
    """Sum usable available stock (current - reserved) for active, non-expired batches."""
    ref_date = today or date.today()
    batches = (
        db.query(InventoryBatch)
        .filter(
            InventoryBatch.facility_id == facility_id,
            InventoryBatch.medicine_id == medicine_id,
            InventoryBatch.status == "active",
            InventoryBatch.expiry_date >= ref_date,
        )
        .all()
    )
    return sum(max(0, b.current_quantity - b.reserved_quantity) for b in batches)


def receive_stock(
    db: Session,
    *,
    facility_id: int,
    medicine_id: int,
    batch_number: str,
    quantity: int,
    manufacturing_date: date,
    expiry_date: date,
    received_date: Optional[date] = None,
    supplier_id: Optional[int] = None,
    storage_condition: str = "room_temp",
    unit_cost: Optional[float] = None,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
    reference_type: str = "manual_receipt",
    reference_id: Optional[int] = None,
) -> InventoryBatch:
    """Receive medicine stock into a batch with validation and audit trail."""
    today = date.today()
    rec_date = received_date or today
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="Received quantity must be positive.")
    if expiry_date < today:
        raise HTTPException(status_code=400, detail="Cannot receive an already-expired batch into active stock.")
    if manufacturing_date > expiry_date:
        raise HTTPException(status_code=400, detail="Manufacturing date cannot be after expiry date.")

    facility = db.query(Facility).filter(Facility.id == facility_id, Facility.is_active == True).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Active facility not found.")
    medicine = db.query(Medicine).filter(Medicine.id == medicine_id, Medicine.is_active == True).first()
    if not medicine:
        raise HTTPException(status_code=404, detail="Active medicine not found.")

    if medicine.storage_requirement == "cold_chain_2_8c" and storage_condition == "room_temp":
        raise HTTPException(
            status_code=400,
            detail=f"Medicine '{medicine.generic_name}' requires cold_chain_2_8c storage, not room_temp.",
        )

    existing = (
        db.query(InventoryBatch)
        .filter(
            InventoryBatch.facility_id == facility_id,
            InventoryBatch.medicine_id == medicine_id,
            InventoryBatch.batch_number == batch_number,
        )
        .first()
    )
    if existing:
        if existing.status in {"expired", "recalled"}:
            raise HTTPException(status_code=400, detail=f"Batch {batch_number} is {existing.status} and cannot receive stock.")
        qty_before = existing.current_quantity
        existing.current_quantity += quantity
        existing.initial_quantity += quantity
        existing.status = "active"
        batch = existing
    else:
        qty_before = 0
        batch = InventoryBatch(
            medicine_id=medicine_id,
            facility_id=facility_id,
            batch_number=batch_number,
            initial_quantity=quantity,
            current_quantity=quantity,
            reserved_quantity=0,
            received_date=rec_date,
            manufacturing_date=manufacturing_date,
            expiry_date=expiry_date,
            supplier_id=supplier_id or medicine.approved_supplier_id,
            storage_condition=storage_condition or medicine.storage_requirement,
            unit_cost=unit_cost if unit_cost is not None else float(medicine.unit_cost),
            status="active",
        )
        db.add(batch)
        db.flush()

    tx = InventoryTransaction(
        batch_id=batch.id,
        facility_id=facility_id,
        medicine_id=medicine_id,
        transaction_type="receipt",
        quantity_delta=quantity,
        reserved_delta=0,
        quantity_before=qty_before,
        quantity_after=batch.current_quantity,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes or f"Stock receipt for batch {batch_number}",
        performed_by_id=user_id,
    )
    db.add(tx)
    log_audit(
        db,
        user_id=user_id,
        action="stock_received",
        entity_type="inventory_batch",
        entity_id=batch.id,
        facility_id=facility_id,
        details={"batch_number": batch_number, "quantity": quantity, "medicine_id": medicine_id},
    )
    db.flush()
    return batch


def consume_stock_fefo(
    db: Session,
    *,
    facility_id: int,
    medicine_id: int,
    quantity: int,
    batch_id: Optional[int] = None,
    consumption_date: Optional[date] = None,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
) -> List[InventoryTransaction]:
    """Consume stock using FEFO (First Expiry, First Out) unless a valid non-expired batch is specified."""
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="Consumption quantity must be positive.")

    today = date.today()
    c_date = consumption_date or today
    sync_expired_batches(db, today)

    medicine = db.query(Medicine).filter(Medicine.id == medicine_id).first()
    if not medicine:
        raise HTTPException(status_code=404, detail="Medicine not found.")

    query = db.query(InventoryBatch).filter(
        InventoryBatch.facility_id == facility_id,
        InventoryBatch.medicine_id == medicine_id,
        InventoryBatch.status == "active",
        InventoryBatch.expiry_date >= today,
    )
    if batch_id is not None:
        query = query.filter(InventoryBatch.id == batch_id)

    batches = query.order_by(InventoryBatch.expiry_date.asc(), InventoryBatch.received_date.asc(), InventoryBatch.id.asc()).all()
    if batch_id is not None and not batches:
        raise HTTPException(
            status_code=400,
            detail="Specified batch is unavailable, expired, quarantined, or does not belong to this facility/medicine.",
        )

    total_usable = sum(b.usable_available_quantity for b in batches)
    if total_usable < quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient usable stock. Requested {quantity}, usable available {total_usable}.",
        )

    remaining = quantity
    txs: List[InventoryTransaction] = []
    for batch in batches:
        if remaining <= 0:
            break
        usable = batch.usable_available_quantity
        if usable <= 0:
            continue
        take = min(usable, remaining)
        qty_before = batch.current_quantity
        batch.current_quantity -= take
        if batch.current_quantity == 0 and batch.reserved_quantity == 0:
            batch.status = "depleted"

        tx = InventoryTransaction(
            batch_id=batch.id,
            facility_id=facility_id,
            medicine_id=medicine_id,
            transaction_type="consumption",
            quantity_delta=-take,
            reserved_delta=0,
            quantity_before=qty_before,
            quantity_after=batch.current_quantity,
            reference_type="fefo_consumption",
            notes=notes or f"FEFO consumption from batch {batch.batch_number}",
            performed_by_id=user_id,
        )
        db.add(tx)
        txs.append(tx)

        rec = ConsumptionRecord(
            facility_id=facility_id,
            medicine_id=medicine_id,
            batch_id=batch.id,
            consumption_date=c_date,
            quantity_consumed=take,
            source="clinical_dispensing",
            recorded_by_id=user_id,
        )
        db.add(rec)
        remaining -= take

    # Check low-stock notification
    post_usable = get_facility_medicine_usable_stock(db, facility_id, medicine_id, today)
    if post_usable <= medicine.min_stock_threshold:
        create_notification(
            db,
            title=f"Low Stock Alert: {medicine.generic_name}",
            message=f"Usable stock dropped to {post_usable} {medicine.unit_of_measure} (threshold: {medicine.min_stock_threshold}).",
            severity="warning" if post_usable > 0 else "critical",
            category="stockout",
            facility_id=facility_id,
            link="/predictions",
        )

    log_audit(
        db,
        user_id=user_id,
        action="stock_consumed",
        entity_type="medicine",
        entity_id=medicine_id,
        facility_id=facility_id,
        details={"quantity": quantity, "batches_touched": len(txs), "remaining_usable": post_usable},
    )
    db.flush()
    return txs


def adjust_batch_stock(
    db: Session,
    *,
    batch_id: int,
    quantity_delta: int,
    reason: str,
    user_id: Optional[int] = None,
) -> InventoryBatch:
    """Adjust batch quantity while preventing negative stock or dipping below reserved quantity."""
    batch = db.query(InventoryBatch).filter(InventoryBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found.")
    if batch.status == "expired" and quantity_delta > 0:
        raise HTTPException(status_code=400, detail="Cannot add stock to an expired batch.")

    new_qty = batch.current_quantity + quantity_delta
    if new_qty < 0:
        raise HTTPException(status_code=400, detail="Adjustment would result in negative inventory.")
    if new_qty < batch.reserved_quantity:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot reduce stock below reserved quantity ({batch.reserved_quantity}).",
        )

    qty_before = batch.current_quantity
    batch.current_quantity = new_qty
    if new_qty == 0 and batch.reserved_quantity == 0 and batch.status == "active":
        batch.status = "depleted"
    elif new_qty > 0 and batch.status == "depleted":
        batch.status = "active"

    tx = InventoryTransaction(
        batch_id=batch.id,
        facility_id=batch.facility_id,
        medicine_id=batch.medicine_id,
        transaction_type="adjustment",
        quantity_delta=quantity_delta,
        reserved_delta=0,
        quantity_before=qty_before,
        quantity_after=new_qty,
        reference_type="manual_adjustment",
        notes=reason,
        performed_by_id=user_id,
    )
    db.add(tx)
    log_audit(
        db,
        user_id=user_id,
        action="stock_adjusted",
        entity_type="inventory_batch",
        entity_id=batch.id,
        facility_id=batch.facility_id,
        details={"quantity_delta": quantity_delta, "reason": reason, "new_quantity": new_qty},
    )
    db.flush()
    return batch


def reserve_or_release_batch(
    db: Session,
    *,
    batch_id: int,
    quantity: int,
    action: str,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
    reference_type: str = "manual_reservation",
    reference_id: Optional[int] = None,
) -> InventoryBatch:
    """Reserve or release stock on a specific active non-expired batch."""
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="Reservation quantity must be positive.")

    today = date.today()
    sync_expired_batches(db, today)
    batch = db.query(InventoryBatch).filter(InventoryBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found.")

    if action == "reserve":
        if batch.status != "active" or batch.expiry_date < today:
            raise HTTPException(status_code=400, detail="Cannot reserve stock from expired or inactive batch.")
        if batch.usable_available_quantity < quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot reserve {quantity}; only {batch.usable_available_quantity} usable units available.",
            )
        batch.reserved_quantity += quantity
        r_delta = quantity
    elif action == "release":
        if batch.reserved_quantity < quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot release {quantity}; only {batch.reserved_quantity} units currently reserved.",
            )
        batch.reserved_quantity -= quantity
        r_delta = -quantity
    else:
        raise HTTPException(status_code=400, detail="Action must be 'reserve' or 'release'.")

    tx = InventoryTransaction(
        batch_id=batch.id,
        facility_id=batch.facility_id,
        medicine_id=batch.medicine_id,
        transaction_type="reservation" if action == "reserve" else "release",
        quantity_delta=0,
        reserved_delta=r_delta,
        quantity_before=batch.current_quantity,
        quantity_after=batch.current_quantity,
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes or f"Stock {action} ({quantity} units)",
        performed_by_id=user_id,
    )
    db.add(tx)
    db.flush()
    return batch
