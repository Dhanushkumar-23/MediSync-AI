"""Smart Resource Redistribution Optimization Engine."""
from datetime import date, datetime, timezone
import json
import math
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models.facility import Facility, FacilityTransportDetail
from app.models.intelligence import ExpiryRisk, RedistributionRecommendation, StockoutPrediction
from app.models.inventory import InventoryBatch
from app.models.medicine import Medicine
from app.models.transfer import TransferItem, TransferRequest
from app.services.audit import get_setting_int
from app.services.inventory_service import sync_expired_batches


def _get_committed_outbound(db: Session) -> Dict[Tuple[int, int], int]:
    """Sum quantities already committed in active outbound transfer requests per (facility, medicine)."""
    rows = (
        db.query(TransferRequest.source_facility_id, TransferItem.medicine_id, TransferItem.requested_quantity, TransferItem.approved_quantity)
        .join(TransferItem, TransferItem.transfer_request_id == TransferRequest.id)
        .filter(TransferRequest.status.in_(["pending_approval", "approved", "dispatched", "in_transit"]))
        .all()
    )
    committed: Dict[Tuple[int, int], int] = {}
    for src_id, med_id, req_q, app_q in rows:
        q = app_q if app_q is not None else req_q
        committed[(src_id, med_id)] = committed.get((src_id, med_id), 0) + int(q)
    return committed


def _get_committed_batch_outbound(db: Session) -> Dict[int, int]:
    """Sum quantities committed per batch_id in active outbound transfers."""
    rows = (
        db.query(TransferItem.batch_id, TransferItem.requested_quantity, TransferItem.approved_quantity)
        .join(TransferRequest, TransferItem.transfer_request_id == TransferRequest.id)
        .filter(TransferRequest.status.in_(["pending_approval", "approved", "dispatched", "in_transit"]))
        .all()
    )
    committed: Dict[int, int] = {}
    for batch_id, req_q, app_q in rows:
        q = app_q if app_q is not None else req_q
        committed[batch_id] = committed.get(batch_id, 0) + int(q)
    return committed


def generate_redistribution_recommendations(
    db: Session,
    *,
    planning_horizon_days: Optional[int] = None,
) -> List[RedistributionRecommendation]:
    """Match shortage facilities with eligible surplus donor batches respecting all constraints."""
    today = date.today()
    sync_expired_batches(db, today)

    horizon = planning_horizon_days or get_setting_int(db, "redistribution_horizon_days", 15)
    donor_protection_days = get_setting_int(db, "donor_protection_days", 7)
    min_dest_shelf_days = get_setting_int(db, "min_destination_shelf_days", 4)

    # Clear previously unacted recommendations so fresh run reflects current inventory state
    db.query(RedistributionRecommendation).filter(
        RedistributionRecommendation.status == "recommended"
    ).delete(synchronize_session=False)
    db.flush()

    facilities = {f.id: f for f in db.query(Facility).filter(Facility.is_active == True, Facility.operating_status == "active").all()}
    medicines = {m.id: m for m in db.query(Medicine).filter(Medicine.is_active == True).all()}
    predictions = db.query(StockoutPrediction).all()
    pred_map: Dict[Tuple[int, int], StockoutPrediction] = {
        (p.facility_id, p.medicine_id): p for p in predictions
    }
    expiry_risks = {
        er.batch_id: er for er in db.query(ExpiryRisk).all()
    }
    transport_map: Dict[Tuple[int, int], FacilityTransportDetail] = {
        (t.from_facility_id, t.to_facility_id): t
        for t in db.query(FacilityTransportDetail).filter(FacilityTransportDetail.is_active == True).all()
    }

    committed_outbound = _get_committed_outbound(db)
    committed_batch_outbound = _get_committed_batch_outbound(db)

    # Track remaining transferable pool per donor (facility_id, medicine_id) and per batch_id across recommendations
    donor_remaining_pool: Dict[Tuple[int, int], int] = {}
    donor_protected_info: Dict[Tuple[int, int], Dict[str, float]] = {}

    # Compute donor transferable pools
    for fac_id in facilities:
        for med_id, med in medicines.items():
            batches = (
                db.query(InventoryBatch)
                .filter(
                    InventoryBatch.facility_id == fac_id,
                    InventoryBatch.medicine_id == med_id,
                    InventoryBatch.status == "active",
                    InventoryBatch.expiry_date >= today,
                )
                .all()
            )
            usable = sum(b.usable_available_quantity for b in batches)
            if usable <= 0:
                continue
            pred = pred_map.get((fac_id, med_id))
            avg_daily = float(pred.avg_daily_consumption) if pred else 0.0
            safety = med.default_safety_stock
            protected_demand = math.ceil(avg_daily * donor_protection_days)
            committed = committed_outbound.get((fac_id, med_id), 0)
            protected_total = safety + protected_demand + committed
            surplus = max(0, usable - protected_total)
            if surplus > 0:
                donor_remaining_pool[(fac_id, med_id)] = surplus
                donor_protected_info[(fac_id, med_id)] = {
                    "usable": usable,
                    "safety_stock": safety,
                    "protected_demand": protected_demand,
                    "committed": committed,
                    "avg_daily": avg_daily,
                    "initial_surplus": surplus,
                }

    # Step 1: Identify shortage facilities ordered by urgency
    shortage_targets: List[Tuple[StockoutPrediction, int]] = []
    for pred in predictions:
        if pred.facility_id not in facilities or pred.medicine_id not in medicines:
            continue
        med = medicines[pred.medicine_id]
        horizon_demand = pred.avg_daily_consumption * horizon
        target_stock = math.ceil(horizon_demand + med.default_safety_stock)
        effective_stock = pred.current_usable_stock + pred.incoming_stock
        deficit = target_stock - effective_stock
        if pred.risk_level in {"critical", "high", "medium"} and deficit > 0:
            shortage_targets.append((pred, deficit))

    risk_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    crit_rank = {"vital": 0, "essential": 1, "desirable": 2}
    shortage_targets.sort(
        key=lambda x: (
            risk_rank.get(x[0].risk_level, 3),
            crit_rank.get(medicines[x[0].medicine_id].criticality, 2),
            x[0].estimated_days_remaining if x[0].estimated_days_remaining is not None else 999.0,
        )
    )

    recommendations: List[RedistributionRecommendation] = []
    now_ts = datetime.now(timezone.utc)

    for dest_pred, deficit in shortage_targets:
        dest_fac = facilities[dest_pred.facility_id]
        med = medicines[dest_pred.medicine_id]
        remaining_need = deficit

        # Gather all eligible donor batches for this medicine across other facilities
        candidate_batches = (
            db.query(InventoryBatch)
            .filter(
                InventoryBatch.medicine_id == med.id,
                InventoryBatch.facility_id != dest_fac.id,
                InventoryBatch.status == "active",
                InventoryBatch.expiry_date > today,
            )
            .order_by(InventoryBatch.expiry_date.asc())
            .all()
        )

        # Score donor batch candidates
        scored_candidates = []
        for batch in candidate_batches:
            src_id = batch.facility_id
            if src_id not in facilities:
                continue
            pool_avail = donor_remaining_pool.get((src_id, med.id), 0)
            if pool_avail <= 0:
                continue

            batch_usable = batch.usable_available_quantity - committed_batch_outbound.get(batch.id, 0)
            if batch_usable <= 0:
                continue

            transport = transport_map.get((src_id, dest_fac.id))
            if not transport:
                continue
            if transport.estimated_travel_hours > transport.max_travel_hours_allowed:
                continue
            if med.storage_requirement in {"cold_chain_2_8c", "frozen"} and not transport.cold_chain_supported:
                continue

            days_until_exp = (batch.expiry_date - today).days
            transit_days = math.ceil(transport.estimated_travel_hours / 24.0)
            if days_until_exp <= transit_days + min_dest_shelf_days:
                continue

            # Ensure destination can reasonably use stock before expiry (cap by destination consumption before expiry if near-expiry)
            usable_days_at_dest = max(1, days_until_exp - transit_days)
            max_consumable_at_dest = (
                math.ceil(dest_pred.avg_daily_consumption * usable_days_at_dest)
                if dest_pred.avg_daily_consumption > 0
                else batch_usable
            )
            feasible_qty = min(remaining_need, pool_avail, batch_usable, max(1, max_consumable_at_dest))
            if feasible_qty <= 0:
                continue

            er = expiry_risks.get(batch.id)
            expiry_units_saved = min(feasible_qty, er.quantity_at_risk) if er else 0

            # Multi-factor transparent score (0-100)
            urg_score = {"critical": 40.0, "high": 28.0, "medium": 16.0}.get(dest_pred.risk_level, 8.0)
            crit_score = {"vital": 20.0, "essential": 14.0, "desirable": 8.0}.get(med.criticality, 10.0)
            exp_score = min(20.0, (expiry_units_saved / max(1, feasible_qty)) * 20.0 + (5.0 if days_until_exp <= 45 else 0.0))
            dist_penalty = min(18.0, (transport.distance_km / 600.0) * 18.0)
            trans_score = max(2.0, 20.0 - dist_penalty)
            total_score = round(urg_score + crit_score + exp_score + trans_score, 2)

            scored_candidates.append(
                (
                    total_score,
                    batch,
                    transport,
                    feasible_qty,
                    expiry_units_saved,
                    {
                        "urgency_score": round(urg_score, 2),
                        "criticality_score": round(crit_score, 2),
                        "expiry_saving_score": round(exp_score, 2),
                        "transport_efficiency_score": round(trans_score, 2),
                    },
                )
            )

        scored_candidates.sort(key=lambda x: x[0], reverse=True)

        for total_score, batch, transport, feasible_qty, expiry_saved, breakdown in scored_candidates:
            if remaining_need <= 0:
                break
            src_id = batch.facility_id
            pool_avail = donor_remaining_pool.get((src_id, med.id), 0)
            qty_to_rec = min(remaining_need, pool_avail, feasible_qty)
            if qty_to_rec <= 0:
                continue

            src_fac = facilities[src_id]
            d_info = donor_protected_info[(src_id, med.id)]
            cost = round(
                float(transport.fixed_dispatch_cost) + qty_to_rec * float(transport.transport_cost_per_unit),
                2,
            )

            days_before = dest_pred.estimated_days_remaining
            if dest_pred.avg_daily_consumption > 0:
                days_after = round(
                    (dest_pred.current_usable_stock + dest_pred.incoming_stock + qty_to_rec)
                    / dest_pred.avg_daily_consumption,
                    2,
                )
            else:
                days_after = None

            if days_before is not None and days_after is not None and days_after > days_before:
                risk_reduction = round(min(100.0, ((days_after - days_before) / max(horizon, 1)) * 100.0), 1)
            else:
                risk_reduction = round(min(100.0, (qty_to_rec / max(deficit, 1)) * 100.0), 1)

            exp_note = (
                f" Additionally saves {expiry_saved} near-expiry units (batch {batch.batch_number}, expires {batch.expiry_date}) from wastage."
                if expiry_saved > 0
                else f" Uses FEFO batch {batch.batch_number} (expires {batch.expiry_date})."
            )
            explanation = (
                f"{dest_fac.name} has {dest_pred.current_usable_stock} usable units of {med.generic_name} "
                f"({days_before or 0:.1f} days remaining at {dest_pred.avg_daily_consumption:.2f} units/day; "
                f"risk={dest_pred.risk_level.upper()}). "
                f"{src_fac.name} holds {int(d_info['usable'])} usable units and requires {int(d_info['safety_stock'] + d_info['protected_demand'])} "
                f"units for safety stock + {donor_protection_days}-day local demand, leaving {int(d_info['initial_surplus'])} transferable surplus units. "
                f"Transferring {qty_to_rec} units covers the gap via simulated {transport.distance_km:.0f} km route "
                f"(~{transport.estimated_travel_hours:.1f} hrs, est. cost INR {cost:.0f}).{exp_note}"
            )

            rec = RedistributionRecommendation(
                source_facility_id=src_id,
                destination_facility_id=dest_fac.id,
                medicine_id=med.id,
                batch_id=batch.id,
                donor_available_quantity=batch.usable_available_quantity,
                recommended_quantity=qty_to_rec,
                destination_stock_before=dest_pred.current_usable_stock,
                destination_days_before=days_before,
                destination_days_after=days_after,
                expected_destination_shortage_date=dest_pred.predicted_stockout_date,
                distance_km=transport.distance_km,
                estimated_travel_hours=transport.estimated_travel_hours,
                estimated_transport_cost=cost,
                batch_expiry_date=batch.expiry_date,
                expiry_risk_units_saved=min(qty_to_rec, expiry_saved),
                priority_score=total_score,
                risk_reduction_pct=risk_reduction,
                status="recommended",
                explanation=explanation,
                scoring_breakdown_json=json.dumps(breakdown),
                generated_at=now_ts,
            )
            db.add(rec)
            recommendations.append(rec)

            # Decrement pool so multiple recommendations don't over-allocate same donor stock
            donor_remaining_pool[(src_id, med.id)] -= qty_to_rec
            committed_batch_outbound[batch.id] = committed_batch_outbound.get(batch.id, 0) + qty_to_rec
            remaining_need -= qty_to_rec

    db.flush()
    return recommendations
