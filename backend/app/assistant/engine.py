"""Hybrid AI Decision Intelligence Assistant grounded strictly in verified DB records."""
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.facility import Facility
from app.models.intelligence import ExpiryRisk, RedistributionRecommendation, StockoutPrediction
from app.models.inventory import ConsumptionRecord, InventoryBatch
from app.models.medicine import Medicine
from app.models.transfer import TransferRequest
from app.optimization.procurement import compute_procurement_recommendations
from app.schemas.assistant import AssistantEvidenceBlock, AssistantQueryResponse

SAFETY_DISCLAIMER = (
    "Advisory Decision-Support Only: All figures reflect live database records and simulated supply-chain models. "
    "MediSync AI never autonomously authorizes medicine transfers or makes clinical treatment decisions."
)


def _match_facility(db: Session, query_lower: str, explicit_facility_id: Optional[int]) -> Optional[Facility]:
    if explicit_facility_id:
        f = db.query(Facility).filter(Facility.id == explicit_facility_id).first()
        if f:
            return f
    for f in db.query(Facility).all():
        short_prefix = f.name.split("—")[0].strip().lower()
        code_spaced = f.code.lower().replace("-", " ")
        if (
            f.name.lower() in query_lower
            or f.code.lower() in query_lower
            or code_spaced in query_lower
            or f.city.lower() in query_lower
            or (len(short_prefix) >= 5 and short_prefix in query_lower)
        ):
            return f
    return None


def _match_medicine(db: Session, query_lower: str) -> Optional[Medicine]:
    meds = db.query(Medicine).all()
    for m in meds:
        code_spaced = m.generic_code.lower().replace("-", " ")
        if (
            m.generic_name.lower() in query_lower
            or m.brand_name.lower() in query_lower
            or m.generic_code.lower() in query_lower
            or code_spaced in query_lower
        ):
            return m
        # Match parenthesized alias e.g. "(Medicine X)" -> "medicine x"
        paren_matches = re.findall(r"\(([^)]+)\)", m.generic_name.lower())
        if any(alias.strip() in query_lower for alias in paren_matches if len(alias.strip()) >= 4):
            return m
    # Check partial token match (excluding generic filler word "medicine")
    for m in meds:
        clean = re.sub(r"[^a-z0-9\s]", " ", m.generic_name.lower())
        tokens = [t for t in clean.split() if len(t) >= 4 and t != "medicine"]
        if any(t in query_lower for t in tokens):
            return m
    return None


def answer_assistant_query(
    db: Session,
    *,
    query: str,
    facility_id: Optional[int] = None,
) -> AssistantQueryResponse:
    q = query.strip()
    ql = q.lower()
    today = date.today()

    facilities = {f.id: f for f in db.query(Facility).all()}
    medicines = {m.id: m for m in db.query(Medicine).all()}
    matched_fac = _match_facility(db, ql, facility_id)
    matched_med = _match_medicine(db, ql)

    sections: List[AssistantEvidenceBlock] = []
    followups = [
        "Which medicines are likely to run out in the next 7 days?",
        "What transfers can reduce the highest shortage risk?",
        "Which batches are at risk of expiry?",
        "Which medicines should be procured?",
    ]

    # Intent 1: What happens if no redistribution action is taken?
    if "no redistribution" in ql or "no action" in ql or "without redistribution" in ql or "do nothing" in ql:
        intent = "counterfactual_impact"
        crit_preds = (
            db.query(StockoutPrediction)
            .filter(StockoutPrediction.risk_level.in_(["critical", "high"]))
            .order_by(StockoutPrediction.estimated_days_remaining.asc())
            .limit(10)
            .all()
        )
        at_risk_exp = (
            db.query(ExpiryRisk)
            .filter(ExpiryRisk.quantity_at_risk > 0)
            .order_by(ExpiryRisk.potential_wastage_value.desc())
            .limit(8)
            .all()
        )
        total_wastage = round(sum(float(e.potential_wastage_value) for e in db.query(ExpiryRisk).all()), 2)
        total_units_waste = sum(e.quantity_at_risk for e in db.query(ExpiryRisk).all())
        recs = db.query(RedistributionRecommendation).filter(RedistributionRecommendation.status == "recommended").all()

        sections.append(
            AssistantEvidenceBlock(
                category="forecasts",
                title="Projected Unmitigated Stockouts (Critical & High Risk)",
                items=[
                    {
                        "facility": facilities[p.facility_id].name,
                        "medicine": medicines[p.medicine_id].generic_name,
                        "usable_stock": p.current_usable_stock,
                        "days_remaining": p.estimated_days_remaining,
                        "projected_stockout_date": p.predicted_stockout_date.isoformat() if p.predicted_stockout_date else "N/A",
                        "risk": p.risk_level.upper(),
                    }
                    for p in crit_preds
                ],
            )
        )
        sections.append(
            AssistantEvidenceBlock(
                category="forecasts",
                title="Projected Expiry Wastage Without Transfer",
                items=[
                    {
                        "facility": facilities[e.facility_id].name,
                        "medicine": medicines[e.medicine_id].generic_name,
                        "days_to_expiry": e.days_until_expiry,
                        "units_at_risk": e.quantity_at_risk,
                        "wastage_value_inr": float(e.potential_wastage_value),
                    }
                    for e in at_risk_exp
                ],
            )
        )
        summary = (
            f"If no redistribution action is taken, {len(crit_preds)} critical/high stockouts remain unmitigated "
            f"(earliest in {crit_preds[0].estimated_days_remaining if crit_preds else 'N/A'} days), and "
            f"{total_units_waste} units (~INR {total_wastage:,.0f}) across near-expiry batches face projected wastage. "
            f"Currently, {len(recs)} feasible redistribution recommendations can offset these risks."
        )
        return AssistantQueryResponse(
            query=q,
            intent=intent,
            summary=summary,
            sections=sections,
            limitations_disclaimer=SAFETY_DISCLAIMER,
            suggested_followups=followups,
        )

    # Intent 2: Why is Facility X at risk of running out of Medicine Y?
    if ("why" in ql and ("risk" in ql or "run out" in ql or "shortage" in ql)) or (matched_fac and matched_med):
        intent = "root_cause_shortage_explanation"
        pred_q = db.query(StockoutPrediction)
        if matched_fac:
            pred_q = pred_q.filter(StockoutPrediction.facility_id == matched_fac.id)
        if matched_med:
            pred_q = pred_q.filter(StockoutPrediction.medicine_id == matched_med.id)
        target_preds = pred_q.order_by(StockoutPrediction.estimated_days_remaining.asc()).limit(5).all()

        if target_preds:
            p = target_preds[0]
            fac = facilities[p.facility_id]
            med = medicines[p.medicine_id]

            hist_total = (
                db.query(func.sum(ConsumptionRecord.quantity_consumed))
                .filter(
                    ConsumptionRecord.facility_id == fac.id,
                    ConsumptionRecord.medicine_id == med.id,
                    ConsumptionRecord.consumption_date >= today - timedelta(days=30),
                )
                .scalar()
                or 0
            )
            sections.append(
                AssistantEvidenceBlock(
                    category="historical_facts",
                    title=f"30-Day Historical Consumption ({fac.name} — {med.generic_name})",
                    items=[
                        {
                            "last_30d_consumed": int(hist_total),
                            "observation_days": p.observation_count,
                            "forecast_method": p.forecast_method,
                            "uncertainty_note": p.uncertainty_note,
                        }
                    ],
                )
            )
            sections.append(
                AssistantEvidenceBlock(
                    category="current_inventory",
                    title="Current Inventory & Incoming Replenishment",
                    items=[
                        {
                            "usable_stock": p.current_usable_stock,
                            "reserved_stock": p.reserved_stock,
                            "incoming_stock": p.incoming_stock,
                            "safety_stock_target": med.default_safety_stock,
                        }
                    ],
                )
            )
            sections.append(
                AssistantEvidenceBlock(
                    category="forecasts",
                    title="Stockout Forecast",
                    items=[
                        {
                            "avg_daily_demand": round(p.avg_daily_consumption, 2),
                            "forecast_7d": p.forecast_demand_7d,
                            "forecast_15d": p.forecast_demand_15d,
                            "estimated_days_remaining": p.estimated_days_remaining,
                            "predicted_stockout_date": p.predicted_stockout_date.isoformat() if p.predicted_stockout_date else "N/A",
                            "risk_level": p.risk_level.upper(),
                        }
                    ],
                )
            )
            recs = (
                db.query(RedistributionRecommendation)
                .filter(
                    RedistributionRecommendation.destination_facility_id == fac.id,
                    RedistributionRecommendation.medicine_id == med.id,
                    RedistributionRecommendation.status == "recommended",
                )
                .all()
            )
            if recs:
                sections.append(
                    AssistantEvidenceBlock(
                        category="recommendations",
                        title="Recommended Donor Transfers",
                        items=[
                            {
                                "source_facility": facilities[r.source_facility_id].name,
                                "recommended_qty": r.recommended_quantity,
                                "distance_km": r.distance_km,
                                "days_after_transfer": r.destination_days_after,
                                "explanation": r.explanation,
                            }
                            for r in recs
                        ],
                    )
                )
            related_trs = (
                db.query(TransferRequest)
                .filter(
                    (TransferRequest.destination_facility_id == fac.id) | (TransferRequest.source_facility_id == fac.id),
                    TransferRequest.status.in_(["pending_approval", "approved", "dispatched", "in_transit", "received"]),
                )
                .order_by(TransferRequest.created_at.desc())
                .limit(5)
                .all()
            )
            if related_trs:
                sections.append(
                    AssistantEvidenceBlock(
                        category="approved_actions",
                        title=f"Active / Completed Transfers Involving {fac.code}",
                        items=[
                            {
                                "transfer_code": t.transfer_code,
                                "route": f"{facilities[t.source_facility_id].code} -> {facilities[t.destination_facility_id].code}",
                                "status": t.status,
                            }
                            for t in related_trs
                        ],
                    )
                )
            summary = (
                f"{fac.name} currently holds {p.current_usable_stock} usable units of {med.generic_name} "
                f"(safety stock target: {med.default_safety_stock}), while average consumption over the past 30 days "
                f"is {p.avg_daily_consumption:.2f} units/day ({int(hist_total)} units total). "
                f"This leaves ~{p.estimated_days_remaining or 0:.1f} days of supply ({p.risk_level.upper()} risk, "
                f"projected stockout: {p.predicted_stockout_date or 'N/A'})."
            )
            return AssistantQueryResponse(
                query=q,
                intent=intent,
                summary=summary,
                sections=sections,
                limitations_disclaimer=SAFETY_DISCLAIMER,
                suggested_followups=followups,
            )

    # Intent 3: Which facility can supply Medicine X? / Surplus facilities
    if "supply" in ql or "surplus" in ql or "donor" in ql:
        intent = "surplus_and_donor_lookup"
        pred_q = db.query(StockoutPrediction)
        if matched_med:
            pred_q = pred_q.filter(StockoutPrediction.medicine_id == matched_med.id)
        surplus_rows = []
        for p in pred_q.all():
            med = medicines[p.medicine_id]
            protected = med.default_safety_stock + int(round(p.avg_daily_consumption * 7))
            surplus = p.current_usable_stock - protected
            if surplus > 0:
                surplus_rows.append(
                    {
                        "facility": facilities[p.facility_id].name,
                        "medicine": med.generic_name,
                        "usable_stock": p.current_usable_stock,
                        "protected_stock": protected,
                        "transferable_surplus": surplus,
                    }
                )
        surplus_rows.sort(key=lambda x: x["transferable_surplus"], reverse=True)
        sections.append(
            AssistantEvidenceBlock(
                category="current_inventory",
                title="Facilities with Transferable Surplus (After Protecting Safety Stock & 7-Day Demand)",
                items=surplus_rows[:12],
            )
        )
        summary = (
            f"Found {len(surplus_rows)} facility-medicine pairs with transferable surplus"
            f"{f' for {matched_med.generic_name}' if matched_med else ''} after protecting safety stock and 7-day local demand."
        )
        return AssistantQueryResponse(
            query=q,
            intent=intent,
            summary=summary,
            sections=sections,
            limitations_disclaimer=SAFETY_DISCLAIMER,
            suggested_followups=followups,
        )

    # Intent 4: Expiry risks
    if "expir" in ql or "wastage" in ql or "near-expiry" in ql:
        intent = "expiry_risk_analysis"
        exp_q = db.query(ExpiryRisk).filter(
            ExpiryRisk.expiry_bucket.in_(["expired", "expiring_7d", "expiring_15d", "expiring_30d", "expiring_60d"])
        )
        if matched_fac:
            exp_q = exp_q.filter(ExpiryRisk.facility_id == matched_fac.id)
        if matched_med:
            exp_q = exp_q.filter(ExpiryRisk.medicine_id == matched_med.id)
        risks = exp_q.order_by(ExpiryRisk.days_until_expiry.asc()).limit(12).all()
        batches = {b.id: b for b in db.query(InventoryBatch).all()}
        sections.append(
            AssistantEvidenceBlock(
                category="forecasts",
                title="Batches Approaching Expiry & Projected Wastage Risk",
                items=[
                    {
                        "facility": facilities[e.facility_id].name,
                        "medicine": medicines[e.medicine_id].generic_name,
                        "batch_number": batches[e.batch_id].batch_number if e.batch_id in batches else str(e.batch_id),
                        "days_until_expiry": e.days_until_expiry,
                        "usable_qty": e.current_usable_quantity,
                        "qty_at_risk": e.quantity_at_risk,
                        "wastage_value_inr": float(e.potential_wastage_value),
                        "recommended_action": e.recommended_action,
                    }
                    for e in risks
                ],
            )
        )
        summary = f"Identified {len(risks)} batches expiring within 60 days or already expired across the filtered scope."
        return AssistantQueryResponse(
            query=q,
            intent=intent,
            summary=summary,
            sections=sections,
            limitations_disclaimer=SAFETY_DISCLAIMER,
            suggested_followups=followups,
        )

    # Intent 5: Redistribution recommendations
    if "transfer" in ql or "redistribut" in ql:
        intent = "redistribution_recommendations"
        recs = (
            db.query(RedistributionRecommendation)
            .filter(RedistributionRecommendation.status == "recommended")
            .order_by(RedistributionRecommendation.priority_score.desc())
            .limit(10)
            .all()
        )
        active_trs = (
            db.query(TransferRequest)
            .filter(TransferRequest.status.in_(["approved", "in_transit", "dispatched", "received"]))
            .order_by(TransferRequest.created_at.desc())
            .limit(5)
            .all()
        )
        sections.append(
            AssistantEvidenceBlock(
                category="recommendations",
                title="Top Ranked Redistribution Recommendations",
                items=[
                    {
                        "source": facilities[r.source_facility_id].name,
                        "destination": facilities[r.destination_facility_id].name,
                        "medicine": medicines[r.medicine_id].generic_name,
                        "recommended_qty": r.recommended_quantity,
                        "priority_score": r.priority_score,
                        "risk_reduction_pct": r.risk_reduction_pct,
                        "expiry_units_saved": r.expiry_risk_units_saved,
                        "explanation": r.explanation,
                    }
                    for r in recs
                ],
            )
        )
        sections.append(
            AssistantEvidenceBlock(
                category="approved_actions",
                title="Recent Authorized / Completed Transfers",
                items=[
                    {
                        "transfer_code": t.transfer_code,
                        "source": facilities[t.source_facility_id].name,
                        "destination": facilities[t.destination_facility_id].name,
                        "status": t.status,
                    }
                    for t in active_trs
                ],
            )
        )
        summary = f"There are {len(recs)} active AI redistribution proposals ranked by shortage reduction, criticality, and expiry savings."
        return AssistantQueryResponse(
            query=q,
            intent=intent,
            summary=summary,
            sections=sections,
            limitations_disclaimer=SAFETY_DISCLAIMER,
            suggested_followups=followups,
        )

    # Intent 6: Procurement
    if "procur" in ql or "purchase" in ql or "order" in ql:
        intent = "procurement_planning"
        proc_recs = compute_procurement_recommendations(db, facility_id=matched_fac.id if matched_fac else None)[:10]
        sections.append(
            AssistantEvidenceBlock(
                category="recommendations",
                title="Recommended Purchase Orders (After Redistribution Deduplication)",
                items=[
                    {
                        "facility": r.facility_name,
                        "medicine": r.medicine_name,
                        "usable_stock": r.current_usable_stock,
                        "covered_by_redistribution": r.covered_by_redistribution,
                        "reorder_point": r.reorder_point,
                        "suggested_order_qty": r.suggested_order_quantity,
                        "estimated_cost_inr": r.estimated_cost,
                        "priority": r.priority.upper(),
                    }
                    for r in proc_recs
                ],
            )
        )
        summary = f"Identified {len(proc_recs)} procurement recommendations where inventory remains below reorder point even after feasible redistribution."
        return AssistantQueryResponse(
            query=q,
            intent=intent,
            summary=summary,
            sections=sections,
            limitations_disclaimer=SAFETY_DISCLAIMER,
            suggested_followups=followups,
        )

    # Intent 7: Imbalance
    if "imbalance" in ql:
        intent = "inventory_imbalance"
        rows = []
        for fid, fac in facilities.items():
            fac_preds = db.query(StockoutPrediction).filter(StockoutPrediction.facility_id == fid).all()
            crit = sum(1 for p in fac_preds if p.risk_level in {"critical", "high"})
            surp = sum(
                1 for p in fac_preds
                if p.current_usable_stock > medicines[p.medicine_id].default_safety_stock + int(round(p.avg_daily_consumption * 7))
            )
            rows.append({"facility": fac.name, "shortage_items": crit, "surplus_items": surp, "imbalance_score": crit + surp})
        rows.sort(key=lambda x: x["imbalance_score"], reverse=True)
        sections.append(
            AssistantEvidenceBlock(
                category="current_inventory",
                title="Facility Inventory Imbalance Ranking",
                items=rows,
            )
        )
        summary = f"Top inventory imbalance is at {rows[0]['facility']} ({rows[0]['shortage_items']} shortages, {rows[0]['surplus_items']} surplus items)." if rows else "No facility data."
        return AssistantQueryResponse(
            query=q,
            intent=intent,
            summary=summary,
            sections=sections,
            limitations_disclaimer=SAFETY_DISCLAIMER,
            suggested_followups=followups,
        )

    # Default / Stockout 7-day / general query
    intent = "stockout_alert_summary"
    horizon_days = 7 if ("7" in ql or "seven" in ql) else 15
    at_risk = (
        db.query(StockoutPrediction)
        .filter(
            StockoutPrediction.estimated_days_remaining != None,
            StockoutPrediction.estimated_days_remaining <= horizon_days,
        )
        .order_by(StockoutPrediction.estimated_days_remaining.asc())
        .limit(12)
        .all()
    )
    sections.append(
        AssistantEvidenceBlock(
            category="forecasts",
            title=f"Medicines Projected to Stock Out Within {horizon_days} Days",
            items=[
                {
                    "facility": facilities[p.facility_id].name,
                    "medicine": medicines[p.medicine_id].generic_name,
                    "usable_stock": p.current_usable_stock,
                    "avg_daily_consumption": round(p.avg_daily_consumption, 2),
                    "days_remaining": p.estimated_days_remaining,
                    "predicted_stockout_date": p.predicted_stockout_date.isoformat() if p.predicted_stockout_date else "N/A",
                    "risk_level": p.risk_level.upper(),
                }
                for p in at_risk
            ],
        )
    )
    summary = f"Found {len(at_risk)} facility-medicine pairs projected to run out within the next {horizon_days} days based on current usable stock and historical demand forecasts."
    return AssistantQueryResponse(
        query=q,
        intent=intent,
        summary=summary,
        sections=sections,
        limitations_disclaimer=SAFETY_DISCLAIMER,
        suggested_followups=followups,
    )
