"""Medicine Expiry Intelligence and Wastage Risk Engine (FEFO-aware)."""
from datetime import date, datetime, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models.intelligence import ExpiryRisk, StockoutPrediction
from app.models.inventory import InventoryBatch
from app.models.medicine import Medicine
from app.services.inventory_service import sync_expired_batches


def classify_expiry_bucket(days_until_expiry: int) -> str:
    if days_until_expiry < 0:
        return "expired"
    if days_until_expiry <= 7:
        return "expiring_7d"
    if days_until_expiry <= 15:
        return "expiring_15d"
    if days_until_expiry <= 30:
        return "expiring_30d"
    if days_until_expiry <= 60:
        return "expiring_60d"
    if days_until_expiry <= 90:
        return "expiring_90d"
    return "safe"


def run_expiry_intelligence(
    db: Session,
    *,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
) -> List[ExpiryRisk]:
    """Compute FEFO-projected consumption before expiry and wastage risk for all batches."""
    today = date.today()
    sync_expired_batches(db, today)

    # Clear scoped old records
    del_q = db.query(ExpiryRisk)
    if facility_id is not None:
        del_q = del_q.filter(ExpiryRisk.facility_id == facility_id)
    if medicine_id is not None:
        del_q = del_q.filter(ExpiryRisk.medicine_id == medicine_id)
    del_q.delete(synchronize_session=False)
    db.flush()

    # Load forecast avg daily demand per (facility_id, medicine_id)
    preds = db.query(StockoutPrediction).all()
    demand_map: Dict[Tuple[int, int], float] = {
        (p.facility_id, p.medicine_id): float(p.avg_daily_consumption) for p in preds
    }

    batch_q = db.query(InventoryBatch).filter(InventoryBatch.current_quantity > 0)
    if facility_id is not None:
        batch_q = batch_q.filter(InventoryBatch.facility_id == facility_id)
    if medicine_id is not None:
        batch_q = batch_q.filter(InventoryBatch.medicine_id == medicine_id)

    batches = batch_q.order_by(
        InventoryBatch.facility_id.asc(),
        InventoryBatch.medicine_id.asc(),
        InventoryBatch.expiry_date.asc(),
    ).all()

    meds = {m.id: m for m in db.query(Medicine).all()}

    # Group batches by (facility, medicine) to simulate FEFO consumption queue
    grouped: Dict[Tuple[int, int], List[InventoryBatch]] = {}
    for b in batches:
        grouped.setdefault((b.facility_id, b.medicine_id), []).append(b)

    now_ts = datetime.now(timezone.utc)
    results: List[ExpiryRisk] = []

    for (fac_id, med_id), group_batches in grouped.items():
        daily_demand = demand_map.get((fac_id, med_id), 0.0)
        med = meds.get(med_id)
        days_consumed_cursor = 0.0

        for b in group_batches:
            days_left = (b.expiry_date - today).days
            bucket = classify_expiry_bucket(days_left)
            usable = max(0, b.current_quantity - b.reserved_quantity)

            if days_left < 0 or b.status == "expired":
                expected_consumed = 0.0
                qty_at_risk = b.current_quantity
                transfer_ok = False
                inelig_reason = "Batch is already expired and must be quarantined/disposed."
                action = "Quarantine immediately and remove from active dispensing; do NOT transfer."
            else:
                # Under FEFO, earlier-expiring batches are consumed first
                if daily_demand > 0 and usable > 0:
                    available_window_days = max(0.0, float(days_left) - days_consumed_cursor)
                    max_consumable = available_window_days * daily_demand
                    expected_consumed = round(min(float(usable), max_consumable), 2)
                    days_for_this_batch = expected_consumed / daily_demand if daily_demand > 0 else 0.0
                    days_consumed_cursor += days_for_this_batch
                else:
                    expected_consumed = 0.0

                qty_at_risk = max(0, int(round(usable - expected_consumed)))

                if b.status in {"quarantined", "recalled"}:
                    transfer_ok = False
                    inelig_reason = f"Batch status is '{b.status}'."
                    action = f"Hold batch ({b.status}); restricted from consumption or transfer."
                elif days_left <= 3:
                    transfer_ok = False
                    inelig_reason = f"Remaining shelf life ({days_left} days) too short for transit and destination handling."
                    action = "Prioritize immediate local clinical consumption if appropriate; too close to expiry for redistribution."
                elif qty_at_risk > 0 and bucket in {"expiring_7d", "expiring_15d", "expiring_30d", "expiring_60d"}:
                    transfer_ok = True
                    inelig_reason = None
                    action = (
                        f"Redistribution candidate: ~{qty_at_risk} units projected unused before expiry ({days_left}d). "
                        "Match with high-demand facility capable of consuming before expiry."
                    )
                elif bucket in {"expiring_7d", "expiring_15d", "expiring_30d"}:
                    transfer_ok = True
                    inelig_reason = None
                    action = "Prioritize local FEFO dispensing; expected to be consumed locally before expiry."
                else:
                    transfer_ok = True
                    inelig_reason = None
                    action = "Normal shelf life; continue standard FEFO rotation."

            unit_cost = float(b.unit_cost or (med.unit_cost if med else 0.0))
            wastage_val = round(qty_at_risk * unit_cost, 2)

            er = ExpiryRisk(
                batch_id=b.id,
                facility_id=fac_id,
                medicine_id=med_id,
                days_until_expiry=days_left,
                expiry_bucket=bucket,
                current_usable_quantity=usable,
                expected_consumed_before_expiry=expected_consumed,
                quantity_at_risk=qty_at_risk,
                potential_wastage_value=wastage_val,
                is_transfer_eligible=transfer_ok,
                ineligibility_reason=inelig_reason,
                recommended_action=action,
                generated_at=now_ts,
            )
            db.add(er)
            results.append(er)

    db.flush()
    return results
