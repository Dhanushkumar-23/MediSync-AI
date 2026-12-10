"""Intelligent Procurement Planning Engine."""
from datetime import date, timedelta
import math
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models.facility import Facility
from app.models.intelligence import RedistributionRecommendation, StockoutPrediction
from app.models.medicine import Medicine, Supplier
from app.models.procurement import PurchaseOrder, PurchaseOrderItem
from app.models.transfer import TransferItem, TransferRequest
from app.schemas.transfer import ProcurementRecommendationOut
from app.services.audit import get_setting_int


def compute_procurement_recommendations(
    db: Session,
    *,
    facility_id: Optional[int] = None,
    planning_horizon_days: Optional[int] = None,
) -> List[ProcurementRecommendationOut]:
    """
    Calculate Reorder Point & Suggested Order Quantity:
    Reorder Point = Avg Daily Demand * Supplier Lead Time + Safety Stock.
    Accounts for usable stock, incoming POs, confirmed transfers, AND feasible redistribution coverage
    to prevent unnecessary procurement.
    """
    today = date.today()
    horizon = planning_horizon_days or get_setting_int(db, "procurement_horizon_days", 30)

    facilities = {f.id: f for f in db.query(Facility).filter(Facility.is_active == True).all()}
    medicines = {m.id: m for m in db.query(Medicine).filter(Medicine.is_active == True).all()}
    suppliers = {s.id: s for s in db.query(Supplier).all()}

    pred_q = db.query(StockoutPrediction)
    if facility_id is not None:
        pred_q = pred_q.filter(StockoutPrediction.facility_id == facility_id)
    predictions = pred_q.all()

    # Incoming POs (pending/approved/ordered)
    po_incoming: Dict[Tuple[int, int], int] = {}
    po_rows = (
        db.query(PurchaseOrder.facility_id, PurchaseOrderItem.medicine_id, PurchaseOrderItem.ordered_quantity, PurchaseOrderItem.received_quantity)
        .join(PurchaseOrderItem, PurchaseOrderItem.purchase_order_id == PurchaseOrder.id)
        .filter(PurchaseOrder.status.in_(["pending_approval", "approved", "ordered"]))
        .all()
    )
    for fid, mid, oq, rq in po_rows:
        po_incoming[(fid, mid)] = po_incoming.get((fid, mid), 0) + max(0, int(oq) - int(rq))

    # Confirmed incoming transfers
    tr_incoming: Dict[Tuple[int, int], int] = {}
    tr_rows = (
        db.query(TransferRequest.destination_facility_id, TransferItem.medicine_id, TransferItem.requested_quantity, TransferItem.approved_quantity)
        .join(TransferItem, TransferItem.transfer_request_id == TransferRequest.id)
        .filter(TransferRequest.status.in_(["pending_approval", "approved", "dispatched", "in_transit"]))
        .all()
    )
    for fid, mid, rq, aq in tr_rows:
        tr_incoming[(fid, mid)] = tr_incoming.get((fid, mid), 0) + int(aq if aq is not None else rq)

    # Feasible open redistribution recommendations
    redist_coverage: Dict[Tuple[int, int], int] = {}
    for rec in db.query(RedistributionRecommendation).filter(RedistributionRecommendation.status == "recommended").all():
        key = (rec.destination_facility_id, rec.medicine_id)
        redist_coverage[key] = redist_coverage.get(key, 0) + rec.recommended_quantity

    results: List[ProcurementRecommendationOut] = []

    for pred in predictions:
        fac = facilities.get(pred.facility_id)
        med = medicines.get(pred.medicine_id)
        if not fac or not med:
            continue

        supplier = suppliers.get(med.approved_supplier_id) if med.approved_supplier_id else None
        lead_time = supplier.default_lead_time_days if supplier else 7
        avg_daily = float(pred.avg_daily_consumption)
        safety_stock = med.default_safety_stock

        reorder_point = math.ceil(avg_daily * lead_time + safety_stock)
        target_horizon_stock = math.ceil(avg_daily * (horizon + lead_time) + safety_stock)

        in_po = po_incoming.get((fac.id, med.id), 0)
        in_tr = tr_incoming.get((fac.id, med.id), 0)
        redist_cov = redist_coverage.get((fac.id, med.id), 0)

        net_position_without_redist = pred.current_usable_stock + in_po + in_tr
        net_position_with_redist = net_position_without_redist + redist_cov

        # Trigger procurement only if inventory position falls below reorder point even after redistribution
        if net_position_with_redist > reorder_point and pred.risk_level == "low":
            continue

        raw_needed = max(0, target_horizon_stock - net_position_with_redist)
        if raw_needed <= 0:
            # Redistribution fully covers the shortage! Do not recommend unnecessary purchase order.
            continue

        # Respect MOQ and pack size rounding
        qty = max(raw_needed, med.min_order_quantity)
        pack = max(1, med.pack_size)
        if qty % pack != 0:
            qty = ((qty // pack) + 1) * pack

        est_cost = round(qty * float(med.unit_cost), 2)
        eta = today + timedelta(days=lead_time)

        if pred.risk_level == "critical" or net_position_with_redist <= safety_stock:
            priority = "critical"
        elif pred.risk_level == "high" or net_position_with_redist <= reorder_point:
            priority = "high"
        else:
            priority = "medium"

        reason = (
            f"Net inventory ({pred.current_usable_stock} usable + {in_po} incoming PO + {in_tr} incoming transfer"
            f"{f' + {redist_cov} covered by redistribution' if redist_cov > 0 else ''}) = {net_position_with_redist} units, "
            f"below {horizon}-day target ({target_horizon_stock} units) / ROP ({reorder_point} units at {avg_daily:.2f}/day, "
            f"{lead_time}d lead time, {safety_stock} safety stock). Rounded to MOQ {med.min_order_quantity} & pack size {pack}."
        )

        results.append(
            ProcurementRecommendationOut(
                facility_id=fac.id,
                facility_name=fac.name,
                facility_code=fac.code,
                medicine_id=med.id,
                medicine_name=med.generic_name,
                generic_code=med.generic_code,
                criticality=med.criticality,
                current_usable_stock=pred.current_usable_stock,
                reserved_stock=pred.reserved_stock,
                incoming_po_stock=in_po,
                incoming_transfer_stock=in_tr,
                covered_by_redistribution=redist_cov,
                avg_daily_demand=round(avg_daily, 2),
                forecast_demand_30d=round(pred.forecast_demand_30d, 1),
                safety_stock=safety_stock,
                lead_time_days=lead_time,
                reorder_point=reorder_point,
                suggested_order_quantity=qty,
                min_order_quantity=med.min_order_quantity,
                pack_size=pack,
                supplier_id=supplier.id if supplier else None,
                supplier_name=supplier.name if supplier else "Unassigned Supplier",
                estimated_cost=est_cost,
                expected_delivery_date=eta,
                priority=priority,
                reason=reason,
            )
        )

    prio_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    results.sort(key=lambda r: (prio_rank.get(r.priority, 3), -r.estimated_cost))
    return results
