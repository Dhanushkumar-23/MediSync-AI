"""Intelligent Procurement Planning and Purchase Orders API routes."""
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
import uuid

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
from app.forecasting.engine import run_stockout_predictions
from app.models.auth import User
from app.models.facility import Facility
from app.models.medicine import Medicine, Supplier
from app.models.procurement import PurchaseOrder, PurchaseOrderItem
from app.optimization.procurement import compute_procurement_recommendations
from app.schemas.transfer import (
    ProcurementRecommendationOut,
    PurchaseOrderCreateRequest,
    PurchaseOrderItemOut,
    PurchaseOrderOut,
)
from app.services.audit import log_audit
from app.services.inventory_service import receive_stock

router = APIRouter(tags=["Procurement"])


def _to_po_out(po: PurchaseOrder) -> PurchaseOrderOut:
    return PurchaseOrderOut(
        id=po.id,
        po_number=po.po_number,
        facility_id=po.facility_id,
        facility_name=po.facility.name if po.facility else str(po.facility_id),
        supplier_id=po.supplier_id,
        supplier_name=po.supplier.name if po.supplier else str(po.supplier_id),
        status=po.status,
        priority=po.priority,
        total_estimated_cost=float(po.total_estimated_cost),
        expected_delivery_date=po.expected_delivery_date,
        reason=po.reason,
        created_at=po.created_at,
        items=[
            PurchaseOrderItemOut(
                id=i.id,
                medicine_id=i.medicine_id,
                medicine_name=i.medicine.generic_name if i.medicine else str(i.medicine_id),
                suggested_quantity=i.suggested_quantity,
                ordered_quantity=i.ordered_quantity,
                received_quantity=i.received_quantity,
                unit_cost=float(i.unit_cost),
                line_total=float(i.line_total),
                reorder_point=i.reorder_point,
                reason=i.reason,
            )
            for i in po.items
        ],
    )


@router.get("/procurement/recommendations", response_model=List[ProcurementRecommendationOut])
def get_procurement_recommendations(
    facility_id: Optional[int] = None,
    horizon_days: Optional[int] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_procurement_recommendations(db, facility_id=facility_id, planning_horizon_days=horizon_days)


@router.post("/procurement/generate", response_model=List[ProcurementRecommendationOut])
def generate_procurement(
    facility_id: Optional[int] = None,
    horizon_days: Optional[int] = None,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    recs = compute_procurement_recommendations(db, facility_id=facility_id, planning_horizon_days=horizon_days)
    log_audit(
        db,
        user_id=current_user.id,
        action="procurement_plan_generated",
        entity_type="procurement",
        facility_id=facility_id,
        details={"recommendations_count": len(recs)},
    )
    db.commit()
    return recs


@router.get("/procurement/orders", response_model=List[PurchaseOrderOut])
def list_purchase_orders(
    facility_id: Optional[int] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(PurchaseOrder).options(
        joinedload(PurchaseOrder.facility),
        joinedload(PurchaseOrder.supplier),
        joinedload(PurchaseOrder.items).joinedload(PurchaseOrderItem.medicine),
    )
    if facility_id:
        q = q.filter(PurchaseOrder.facility_id == facility_id)
    orders = q.order_by(PurchaseOrder.created_at.desc()).all()
    return [_to_po_out(o) for o in orders]


@router.post("/procurement/orders", response_model=PurchaseOrderOut, status_code=201)
def create_purchase_order(
    payload: PurchaseOrderCreateRequest,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    fac = db.query(Facility).filter(Facility.id == payload.facility_id, Facility.is_active == True).first()
    sup = db.query(Supplier).filter(Supplier.id == payload.supplier_id).first()
    if not fac or not sup:
        raise HTTPException(status_code=404, detail="Facility or supplier not found.")

    po_num = f"PO-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:5].upper()}"
    po = PurchaseOrder(
        po_number=po_num,
        facility_id=fac.id,
        supplier_id=sup.id,
        status="pending_approval",
        priority=payload.priority,
        expected_delivery_date=date.today() + timedelta(days=sup.default_lead_time_days),
        reason=payload.reason or "Generated from intelligent procurement recommendation",
        requested_by_id=current_user.id,
        total_estimated_cost=0,
    )
    db.add(po)
    db.flush()

    total_cost = 0.0
    for it in payload.items:
        med = db.query(Medicine).filter(Medicine.id == it.medicine_id).first()
        if not med:
            raise HTTPException(status_code=404, detail=f"Medicine {it.medicine_id} not found.")
        line_total = round(float(med.unit_cost) * it.ordered_quantity, 2)
        total_cost += line_total
        db.add(
            PurchaseOrderItem(
                purchase_order_id=po.id,
                medicine_id=med.id,
                suggested_quantity=it.suggested_quantity,
                ordered_quantity=it.ordered_quantity,
                unit_cost=float(med.unit_cost),
                line_total=line_total,
                reorder_point=it.reorder_point,
                reason=it.reason,
            )
        )
    po.total_estimated_cost = round(total_cost, 2)
    log_audit(
        db,
        user_id=current_user.id,
        action="purchase_order_created",
        entity_type="purchase_order",
        entity_id=po.id,
        facility_id=fac.id,
        details={"po_number": po_num, "total_cost": total_cost},
    )
    db.commit()
    return (
        db.query(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.facility),
            joinedload(PurchaseOrder.supplier),
            joinedload(PurchaseOrder.items).joinedload(PurchaseOrderItem.medicine),
        )
        .filter(PurchaseOrder.id == po.id)
        .first()
    )


@router.post("/procurement/orders/{po_id}/approve", response_model=PurchaseOrderOut)
def approve_purchase_order(
    po_id: int,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_SUPPLY_CHAIN_MANAGER])),
    db: Session = Depends(get_db),
):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found.")
    if po.status != "pending_approval":
        raise HTTPException(status_code=400, detail=f"PO cannot be approved in status '{po.status}'.")
    po.status = "approved"
    po.approved_by_id = current_user.id
    po.approved_at = datetime.now(timezone.utc)
    log_audit(
        db,
        user_id=current_user.id,
        action="purchase_order_approved",
        entity_type="purchase_order",
        entity_id=po.id,
        facility_id=po.facility_id,
    )
    db.commit()
    return _to_po_out(
        db.query(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.facility),
            joinedload(PurchaseOrder.supplier),
            joinedload(PurchaseOrder.items).joinedload(PurchaseOrderItem.medicine),
        )
        .filter(PurchaseOrder.id == po.id)
        .first()
    )


@router.post("/procurement/orders/{po_id}/receive", response_model=PurchaseOrderOut)
def receive_purchase_order(
    po_id: int,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST])),
    db: Session = Depends(get_db),
):
    po = (
        db.query(PurchaseOrder)
        .options(joinedload(PurchaseOrder.items).joinedload(PurchaseOrderItem.medicine))
        .filter(PurchaseOrder.id == po_id)
        .first()
    )
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found.")
    if po.status not in {"approved", "ordered"}:
        raise HTTPException(status_code=400, detail=f"PO must be approved before receiving (current: '{po.status}').")

    today = date.today()
    for item in po.items:
        qty = item.ordered_quantity - item.received_quantity
        if qty <= 0:
            continue
        item.received_quantity = item.ordered_quantity
        receive_stock(
            db,
            facility_id=po.facility_id,
            medicine_id=item.medicine_id,
            batch_number=f"{po.po_number}-{item.medicine.generic_code}",
            quantity=qty,
            manufacturing_date=today - timedelta(days=30),
            expiry_date=today + timedelta(days=365),
            received_date=today,
            supplier_id=po.supplier_id,
            storage_condition=item.medicine.storage_requirement,
            unit_cost=float(item.unit_cost),
            notes=f"Simulated PO receipt for {po.po_number}",
            user_id=current_user.id,
            reference_type="purchase_order",
            reference_id=po.id,
        )
        run_stockout_predictions(db, facility_id=po.facility_id, medicine_id=item.medicine_id)

    po.status = "received"
    po.received_at = datetime.now(timezone.utc)
    db.commit()
    return _to_po_out(
        db.query(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.facility),
            joinedload(PurchaseOrder.supplier),
            joinedload(PurchaseOrder.items).joinedload(PurchaseOrderItem.medicine),
        )
        .filter(PurchaseOrder.id == po.id)
        .first()
    )


@router.post("/procurement/orders/{po_id}/cancel", response_model=PurchaseOrderOut)
def cancel_purchase_order(
    po_id: int,
    reason: Optional[str] = None,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_SUPPLY_CHAIN_MANAGER])),
    db: Session = Depends(get_db),
):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found.")
    if po.status not in {"pending_approval", "approved"}:
        raise HTTPException(status_code=400, detail=f"PO cannot be cancelled in status '{po.status}'.")
    po.status = "cancelled"
    if reason:
        po.reason = f"{po.reason or ''} | Cancelled: {reason}".strip(" |")
    log_audit(
        db,
        user_id=current_user.id,
        action="purchase_order_cancelled",
        entity_type="purchase_order",
        entity_id=po.id,
        facility_id=po.facility_id,
        details={"po_number": po.po_number, "reason": reason or ""},
    )
    db.commit()
    return _to_po_out(
        db.query(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.facility),
            joinedload(PurchaseOrder.supplier),
            joinedload(PurchaseOrder.items).joinedload(PurchaseOrderItem.medicine),
        )
        .filter(PurchaseOrder.id == po.id)
        .first()
    )
