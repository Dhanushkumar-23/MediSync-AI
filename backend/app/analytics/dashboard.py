"""Executive Dashboard & Facility Comparison Analytics (computed directly from DB records)."""
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.facility import Facility
from app.models.intelligence import ExpiryRisk, RedistributionRecommendation, StockoutPrediction
from app.models.inventory import ConsumptionRecord, InventoryBatch
from app.models.medicine import Medicine, MedicineCategory
from app.models.transfer import TransferItem, TransferRequest
from app.optimization.procurement import compute_procurement_recommendations
from app.services.inventory_service import sync_expired_batches


def get_dashboard_analytics(
    db: Session,
    *,
    facility_id: Optional[int] = None,
    category_id: Optional[int] = None,
    days: int = 30,
    search: Optional[str] = None,
) -> Dict[str, Any]:
    today = date.today()
    sync_expired_batches(db, today)
    start_date = today - timedelta(days=days)

    fac_q = db.query(Facility).filter(Facility.is_active == True)
    if facility_id is not None:
        fac_q = fac_q.filter(Facility.id == facility_id)
    facilities = fac_q.all()
    fac_ids = {f.id for f in facilities}

    med_q = db.query(Medicine).filter(Medicine.is_active == True)
    if category_id is not None:
        med_q = med_q.filter(Medicine.category_id == category_id)
    if search:
        like = f"%{search.strip()}%"
        med_q = med_q.filter(
            (Medicine.generic_name.ilike(like))
            | (Medicine.brand_name.ilike(like))
            | (Medicine.generic_code.ilike(like))
        )
    medicines = med_q.all()
    med_ids = {m.id for m in medicines}
    med_map = {m.id: m for m in medicines}
    fac_map = {f.id: f for f in facilities}

    batches = db.query(InventoryBatch).filter(InventoryBatch.current_quantity > 0).all()
    filtered_batches = [
        b for b in batches if b.facility_id in fac_ids and b.medicine_id in med_ids
    ]

    total_available_stock = sum(
        b.usable_available_quantity
        for b in filtered_batches
        if b.status == "active" and b.expiry_date >= today
    )

    preds = [
        p for p in db.query(StockoutPrediction).all()
        if p.facility_id in fac_ids and p.medicine_id in med_ids
    ]
    critical_stockouts = sum(1 for p in preds if p.risk_level == "critical")
    predicted_shortages = sum(1 for p in preds if p.risk_level in {"critical", "high", "medium"})

    expiry_risks = [
        e for e in db.query(ExpiryRisk).all()
        if e.facility_id in fac_ids and e.medicine_id in med_ids
    ]
    near_expiry_batches = sum(
        1 for e in expiry_risks if e.expiry_bucket in {"expiring_7d", "expiring_15d", "expiring_30d", "expiring_60d"}
    )
    potential_wastage_units = sum(e.quantity_at_risk for e in expiry_risks)
    potential_wastage_value = round(sum(float(e.potential_wastage_value) for e in expiry_risks), 2)

    # Surplus availability: units above safety stock + 7d demand
    surplus_units = 0
    for p in preds:
        med = med_map.get(p.medicine_id)
        if not med:
            continue
        protected = med.default_safety_stock + int(round(p.avg_daily_consumption * 7))
        if p.current_usable_stock > protected:
            surplus_units += (p.current_usable_stock - protected)

    pending_transfers = (
        db.query(TransferRequest)
        .filter(TransferRequest.status.in_(["pending_approval", "approved", "dispatched", "in_transit"]))
    )
    if facility_id is not None:
        pending_transfers = pending_transfers.filter(
            (TransferRequest.source_facility_id == facility_id)
            | (TransferRequest.destination_facility_id == facility_id)
        )
    pending_transfer_count = pending_transfers.count()

    proc_recs = compute_procurement_recommendations(db, facility_id=facility_id)
    if category_id is not None or search:
        proc_recs = [r for r in proc_recs if r.medicine_id in med_ids]

    open_redist_q = db.query(RedistributionRecommendation).filter(RedistributionRecommendation.status == "recommended")
    if facility_id is not None:
        open_redist_q = open_redist_q.filter(
            (RedistributionRecommendation.source_facility_id == facility_id)
            | (RedistributionRecommendation.destination_facility_id == facility_id)
        )
    if category_id is not None or search:
        open_redist_q = open_redist_q.filter(RedistributionRecommendation.medicine_id.in_(med_ids)) if med_ids else open_redist_q.filter(False)
    open_redist_count = open_redist_q.count()

    kpis = {
        "total_facilities": len(facilities),
        "total_medicines": len(medicines),
        "total_available_stock": total_available_stock,
        "critical_stockout_alerts": critical_stockouts,
        "predicted_shortages": predicted_shortages,
        "near_expiry_batches": near_expiry_batches,
        "potential_wastage_units": potential_wastage_units,
        "potential_wastage_value": potential_wastage_value,
        "surplus_medicine_units": surplus_units,
        "pending_transfer_requests": pending_transfer_count,
        "pending_procurement_recommendations": len(proc_recs),
        "open_redistribution_recommendations": open_redist_count,
    }

    # 1 & 4: Facility-wise inventory & stock availability
    fac_stock: Dict[int, Dict[str, Any]] = {
        f.id: {
            "facility_id": f.id,
            "facility_code": f.code,
            "facility_name": f.name,
            "city": f.city,
            "usable_stock": 0,
            "reserved_stock": 0,
            "near_expiry_stock": 0,
            "critical_alerts": 0,
        }
        for f in facilities
    }
    for b in filtered_batches:
        entry = fac_stock.get(b.facility_id)
        if not entry:
            continue
        if b.status == "active" and b.expiry_date >= today:
            entry["usable_stock"] += b.usable_available_quantity
            entry["reserved_stock"] += b.reserved_quantity
            if (b.expiry_date - today).days <= 30:
                entry["near_expiry_stock"] += b.usable_available_quantity
    for p in preds:
        if p.risk_level == "critical" and p.facility_id in fac_stock:
            fac_stock[p.facility_id]["critical_alerts"] += 1

    # 2: Predicted shortages over 7, 15, 30 days
    shortage_horizons = [
        {
            "horizon": "Next 7 Days",
            "critical": sum(1 for p in preds if p.estimated_days_remaining is not None and p.estimated_days_remaining <= 7 and p.risk_level == "critical"),
            "at_risk": sum(1 for p in preds if p.estimated_days_remaining is not None and p.estimated_days_remaining <= 7),
        },
        {
            "horizon": "Next 15 Days",
            "critical": sum(1 for p in preds if p.estimated_days_remaining is not None and p.estimated_days_remaining <= 15 and p.risk_level in {"critical", "high"}),
            "at_risk": sum(1 for p in preds if p.estimated_days_remaining is not None and p.estimated_days_remaining <= 15),
        },
        {
            "horizon": "Next 30 Days",
            "critical": sum(1 for p in preds if p.estimated_days_remaining is not None and p.estimated_days_remaining <= 30 and p.risk_level in {"critical", "high"}),
            "at_risk": sum(1 for p in preds if p.estimated_days_remaining is not None and p.estimated_days_remaining <= 30),
        },
    ]

    # 3: Expiry risk distribution
    bucket_labels = [
        ("expired", "Expired"),
        ("expiring_7d", "<= 7 Days"),
        ("expiring_15d", "8-15 Days"),
        ("expiring_30d", "16-30 Days"),
        ("expiring_60d", "31-60 Days"),
        ("expiring_90d", "61-90 Days"),
        ("safe", "> 90 Days"),
    ]
    expiry_distribution = []
    for b_key, b_label in bucket_labels:
        matching = [e for e in expiry_risks if e.expiry_bucket == b_key]
        expiry_distribution.append(
            {
                "bucket": b_key,
                "label": b_label,
                "batch_count": len(matching),
                "units_at_risk": sum(e.quantity_at_risk for e in matching),
                "wastage_value": round(sum(float(e.potential_wastage_value) for e in matching), 2),
            }
        )

    # 5: Consumption trends (daily totals over selected window)
    if not med_ids:
        consumption_trends = []
    else:
        cons_q = (
            db.query(ConsumptionRecord.consumption_date, func.sum(ConsumptionRecord.quantity_consumed))
            .filter(ConsumptionRecord.consumption_date >= start_date)
        )
        if facility_id is not None:
            cons_q = cons_q.filter(ConsumptionRecord.facility_id == facility_id)
        if category_id is not None or search:
            cons_q = cons_q.filter(ConsumptionRecord.medicine_id.in_(med_ids))
        cons_rows = cons_q.group_by(ConsumptionRecord.consumption_date).order_by(ConsumptionRecord.consumption_date.asc()).all()
        consumption_trends = [
            {"date": r[0].isoformat(), "quantity": int(r[1])} for r in cons_rows
        ]

    # 6: Redistribution activity by status
    tr_status_counts: Dict[str, int] = {}
    for tr in db.query(TransferRequest).all():
        if facility_id is not None and facility_id not in {tr.source_facility_id, tr.destination_facility_id}:
            continue
        tr_status_counts[tr.status] = tr_status_counts.get(tr.status, 0) + 1
    redistribution_activity = [
        {"status": k, "count": v} for k, v in tr_status_counts.items()
    ]

    # 7: Procurement requirements (top 8 by estimated cost)
    procurement_chart = [
        {
            "medicine": f"{r.medicine_name} ({r.facility_code})",
            "suggested_qty": r.suggested_order_quantity,
            "estimated_cost": r.estimated_cost,
            "priority": r.priority,
        }
        for r in proc_recs[:8]
    ]

    # 8: Critical medicine risk indicators (top 10 riskiest predictions)
    risk_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    sorted_preds = sorted(
        preds,
        key=lambda p: (
            risk_order.get(p.risk_level, 3),
            p.estimated_days_remaining if p.estimated_days_remaining is not None else 999.0,
        ),
    )
    critical_indicators = [
        {
            "facility_id": p.facility_id,
            "facility_name": fac_map[p.facility_id].name if p.facility_id in fac_map else str(p.facility_id),
            "facility_code": fac_map[p.facility_id].code if p.facility_id in fac_map else "",
            "medicine_id": p.medicine_id,
            "medicine_name": med_map[p.medicine_id].generic_name if p.medicine_id in med_map else str(p.medicine_id),
            "criticality": med_map[p.medicine_id].criticality if p.medicine_id in med_map else "essential",
            "usable_stock": p.current_usable_stock,
            "avg_daily": round(p.avg_daily_consumption, 2),
            "days_remaining": p.estimated_days_remaining,
            "risk_level": p.risk_level,
        }
        for p in sorted_preds[:10]
    ]

    return {
        "kpis": kpis,
        "facility_distribution": list(fac_stock.values()),
        "shortage_horizons": shortage_horizons,
        "expiry_distribution": expiry_distribution,
        "consumption_trends": consumption_trends,
        "redistribution_activity": redistribution_activity,
        "procurement_requirements": procurement_chart,
        "critical_indicators": critical_indicators,
    }


def get_facility_comparison(db: Session, facility_ids: Optional[List[int]] = None) -> List[Dict[str, Any]]:
    today = date.today()
    fac_q = db.query(Facility).filter(Facility.is_active == True)
    if facility_ids:
        fac_q = fac_q.filter(Facility.id.in_(facility_ids))
    facilities = fac_q.all()
    medicines = {m.id: m for m in db.query(Medicine).filter(Medicine.is_active == True).all()}

    preds = db.query(StockoutPrediction).all()
    pred_map = {(p.facility_id, p.medicine_id): p for p in preds}

    comparison: List[Dict[str, Any]] = []
    for fac in facilities:
        batches = (
            db.query(InventoryBatch)
            .filter(
                InventoryBatch.facility_id == fac.id,
                InventoryBatch.status == "active",
                InventoryBatch.expiry_date >= today,
            )
            .all()
        )
        total_usable = sum(b.usable_available_quantity for b in batches)
        total_reserved = sum(b.reserved_quantity for b in batches)
        near_exp = sum(b.usable_available_quantity for b in batches if (b.expiry_date - today).days <= 30)
        fac_preds = [p for (fid, _), p in pred_map.items() if fid == fac.id]
        crit = sum(1 for p in fac_preds if p.risk_level == "critical")
        high = sum(1 for p in fac_preds if p.risk_level == "high")
        surplus_cnt = 0
        for p in fac_preds:
            m = medicines.get(p.medicine_id)
            if m and p.current_usable_stock > m.default_safety_stock + int(round(p.avg_daily_consumption * 7)):
                surplus_cnt += 1

        comparison.append(
            {
                "facility_id": fac.id,
                "code": fac.code,
                "name": fac.name,
                "city": fac.city,
                "facility_type": fac.facility_type,
                "storage_capacity": fac.storage_capacity,
                "total_usable_stock": total_usable,
                "total_reserved_stock": total_reserved,
                "utilization_pct": round((total_usable / max(1, fac.storage_capacity)) * 100.0, 1),
                "near_expiry_units": near_exp,
                "critical_shortages": crit,
                "high_shortages": high,
                "surplus_medicines_count": surplus_cnt,
                "active_batches": len(batches),
            }
        )
    return comparison
