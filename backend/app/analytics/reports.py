"""Downloadable Reports Engine: 10 operational reports in JSON, CSV, and PDF formats."""
import csv
from datetime import date, datetime, time, timedelta, timezone
import io
from typing import Any, Dict, List, Optional, Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.facility import Facility
from app.models.intelligence import ExpiryRisk, RedistributionRecommendation, StockoutPrediction
from app.models.inventory import ConsumptionRecord, InventoryBatch
from app.models.medicine import Medicine
from app.models.system import AuditLog
from app.models.transfer import TransferItem, TransferRequest
from app.optimization.procurement import compute_procurement_recommendations


REPORT_TYPES = {
    "inventory": "Facility Inventory Report",
    "consumption": "Medicine Consumption Report",
    "stockout": "Predicted Stockout Report",
    "expiry": "Medicine Expiry Report",
    "wastage": "Wastage Risk Report",
    "redistribution": "Redistribution Recommendations Report",
    "procurement": "Procurement Planning Report",
    "transfers": "Transfer Transaction Report",
    "forecast_performance": "Forecast Performance Report",
    "activity": "System Activity & Audit Report",
}


def build_report_data(
    db: Session,
    report_type: str,
    *,
    facility_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Tuple[str, List[str], List[List[Any]]]:
    """Return (title, columns, rows) for any of the 10 report types."""
    if report_type not in REPORT_TYPES:
        raise ValueError(f"Unsupported report type: {report_type}")

    title = REPORT_TYPES[report_type]
    today = date.today()
    s_date = start_date or (today - timedelta(days=30))
    e_date = end_date or today

    facilities = {f.id: f for f in db.query(Facility).all()}
    medicines = {m.id: m for m in db.query(Medicine).all()}

    if report_type == "inventory":
        cols = ["Facility", "Medicine", "Generic Code", "Batch #", "Current Qty", "Reserved", "Usable", "Expiry Date", "Status"]
        q = db.query(InventoryBatch)
        if facility_id:
            q = q.filter(InventoryBatch.facility_id == facility_id)
        rows = [
            [
                facilities[b.facility_id].name if b.facility_id in facilities else str(b.facility_id),
                medicines[b.medicine_id].generic_name if b.medicine_id in medicines else str(b.medicine_id),
                medicines[b.medicine_id].generic_code if b.medicine_id in medicines else "",
                b.batch_number,
                b.current_quantity,
                b.reserved_quantity,
                b.usable_available_quantity,
                b.expiry_date.isoformat(),
                b.status,
            ]
            for b in q.order_by(InventoryBatch.facility_id, InventoryBatch.expiry_date).all()
        ]
        return title, cols, rows

    if report_type == "consumption":
        cols = ["Facility", "Medicine", "Total Consumed", "Observation Days", "Avg Daily", "Window Start", "Window End"]
        q = (
            db.query(
                ConsumptionRecord.facility_id,
                ConsumptionRecord.medicine_id,
                func.sum(ConsumptionRecord.quantity_consumed),
                func.count(func.distinct(ConsumptionRecord.consumption_date)),
            )
            .filter(ConsumptionRecord.consumption_date >= s_date, ConsumptionRecord.consumption_date <= e_date)
        )
        if facility_id:
            q = q.filter(ConsumptionRecord.facility_id == facility_id)
        agg = q.group_by(ConsumptionRecord.facility_id, ConsumptionRecord.medicine_id).all()
        days_span = max(1, (e_date - s_date).days + 1)
        rows = [
            [
                facilities[fid].name if fid in facilities else str(fid),
                medicines[mid].generic_name if mid in medicines else str(mid),
                int(total),
                int(obs),
                round(float(total) / days_span, 2),
                s_date.isoformat(),
                e_date.isoformat(),
            ]
            for fid, mid, total, obs in agg
        ]
        return title, cols, rows

    if report_type == "stockout":
        cols = ["Facility", "Medicine", "Usable Stock", "Avg Daily", "Days Left", "Stockout Date", "Risk Level", "Method"]
        q = db.query(StockoutPrediction)
        if facility_id:
            q = q.filter(StockoutPrediction.facility_id == facility_id)
        rows = [
            [
                facilities[p.facility_id].name if p.facility_id in facilities else str(p.facility_id),
                medicines[p.medicine_id].generic_name if p.medicine_id in medicines else str(p.medicine_id),
                p.current_usable_stock,
                round(p.avg_daily_consumption, 2),
                p.estimated_days_remaining if p.estimated_days_remaining is not None else "N/A",
                p.predicted_stockout_date.isoformat() if p.predicted_stockout_date else "None (90d+)",
                p.risk_level.upper(),
                p.forecast_method,
            ]
            for p in q.order_by(StockoutPrediction.estimated_days_remaining.asc()).all()
        ]
        return title, cols, rows

    if report_type == "expiry":
        cols = ["Facility", "Medicine", "Batch #", "Days Left", "Bucket", "Usable Qty", "Expected Consumed", "Qty At Risk", "Transfer Eligible"]
        q = db.query(ExpiryRisk)
        if facility_id:
            q = q.filter(ExpiryRisk.facility_id == facility_id)
        batches = {b.id: b for b in db.query(InventoryBatch).all()}
        rows = [
            [
                facilities[e.facility_id].name if e.facility_id in facilities else str(e.facility_id),
                medicines[e.medicine_id].generic_name if e.medicine_id in medicines else str(e.medicine_id),
                batches[e.batch_id].batch_number if e.batch_id in batches else str(e.batch_id),
                e.days_until_expiry,
                e.expiry_bucket,
                e.current_usable_quantity,
                e.expected_consumed_before_expiry,
                e.quantity_at_risk,
                "Yes" if e.is_transfer_eligible else "No",
            ]
            for e in q.order_by(ExpiryRisk.days_until_expiry.asc()).all()
        ]
        return title, cols, rows

    if report_type == "wastage":
        cols = ["Facility", "Medicine", "Days Left", "Qty At Risk", "Potential Wastage (INR)", "Recommended Action"]
        q = db.query(ExpiryRisk).filter(ExpiryRisk.quantity_at_risk > 0)
        if facility_id:
            q = q.filter(ExpiryRisk.facility_id == facility_id)
        rows = [
            [
                facilities[e.facility_id].name if e.facility_id in facilities else str(e.facility_id),
                medicines[e.medicine_id].generic_name if e.medicine_id in medicines else str(e.medicine_id),
                e.days_until_expiry,
                e.quantity_at_risk,
                float(e.potential_wastage_value),
                e.recommended_action[:90],
            ]
            for e in q.order_by(ExpiryRisk.potential_wastage_value.desc()).all()
        ]
        return title, cols, rows

    if report_type == "redistribution":
        cols = ["Source", "Destination", "Medicine", "Qty", "Distance (km)", "Travel (hrs)", "Expiry Saved", "Score", "Status"]
        q = db.query(RedistributionRecommendation)
        if facility_id:
            q = q.filter(
                (RedistributionRecommendation.source_facility_id == facility_id)
                | (RedistributionRecommendation.destination_facility_id == facility_id)
            )
        if start_date:
            q = q.filter(RedistributionRecommendation.generated_at >= datetime.combine(start_date, time.min, tzinfo=timezone.utc))
        if end_date:
            q = q.filter(RedistributionRecommendation.generated_at <= datetime.combine(end_date, time.max, tzinfo=timezone.utc))
        rows = [
            [
                facilities[r.source_facility_id].name if r.source_facility_id in facilities else str(r.source_facility_id),
                facilities[r.destination_facility_id].name if r.destination_facility_id in facilities else str(r.destination_facility_id),
                medicines[r.medicine_id].generic_name if r.medicine_id in medicines else str(r.medicine_id),
                r.recommended_quantity,
                r.distance_km,
                r.estimated_travel_hours,
                r.expiry_risk_units_saved,
                r.priority_score,
                r.status,
            ]
            for r in q.order_by(RedistributionRecommendation.priority_score.desc()).all()
        ]
        return title, cols, rows

    if report_type == "procurement":
        cols = ["Facility", "Medicine", "Usable Stock", "Redist Covered", "ROP", "Suggested Qty", "Supplier", "Est Cost (INR)", "Priority"]
        recs = compute_procurement_recommendations(db, facility_id=facility_id)
        rows = [
            [
                r.facility_name,
                r.medicine_name,
                r.current_usable_stock,
                r.covered_by_redistribution,
                r.reorder_point,
                r.suggested_order_quantity,
                r.supplier_name or "N/A",
                r.estimated_cost,
                r.priority.upper(),
            ]
            for r in recs
        ]
        return title, cols, rows

    if report_type == "transfers":
        cols = ["Transfer Code", "Source", "Destination", "Status", "Priority", "Items Qty", "Created At", "Received At"]
        q = db.query(TransferRequest)
        if facility_id:
            q = q.filter(
                (TransferRequest.source_facility_id == facility_id)
                | (TransferRequest.destination_facility_id == facility_id)
            )
        if start_date:
            q = q.filter(TransferRequest.created_at >= datetime.combine(start_date, time.min, tzinfo=timezone.utc))
        if end_date:
            q = q.filter(TransferRequest.created_at <= datetime.combine(end_date, time.max, tzinfo=timezone.utc))
        rows = []
        for tr in q.order_by(TransferRequest.created_at.desc()).all():
            qty_sum = sum((i.received_quantity or i.approved_quantity or i.requested_quantity) for i in tr.items)
            rows.append(
                [
                    tr.transfer_code,
                    facilities[tr.source_facility_id].name if tr.source_facility_id in facilities else str(tr.source_facility_id),
                    facilities[tr.destination_facility_id].name if tr.destination_facility_id in facilities else str(tr.destination_facility_id),
                    tr.status,
                    tr.priority,
                    qty_sum,
                    tr.created_at.strftime("%Y-%m-%d %H:%M"),
                    tr.received_at.strftime("%Y-%m-%d %H:%M") if tr.received_at else "-",
                ]
            )
        return title, cols, rows

    if report_type == "forecast_performance":
        cols = ["Facility", "Medicine", "Method", "Observations", "Avg Daily", "MAE", "RMSE", "Insufficient Data", "Notes"]
        q = db.query(StockoutPrediction)
        if facility_id:
            q = q.filter(StockoutPrediction.facility_id == facility_id)
        rows = [
            [
                facilities[p.facility_id].name if p.facility_id in facilities else str(p.facility_id),
                medicines[p.medicine_id].generic_name if p.medicine_id in medicines else str(p.medicine_id),
                p.forecast_method,
                p.observation_count,
                round(p.avg_daily_consumption, 2),
                round(p.forecast.mae, 3) if p.forecast and p.forecast.mae is not None else "N/A",
                round(p.forecast.rmse, 3) if p.forecast and p.forecast.rmse is not None else "N/A",
                "Yes" if p.is_insufficient_data else "No",
                p.uncertainty_note[:75],
            ]
            for p in q.all()
        ]
        return title, cols, rows

    # activity
    cols = ["Timestamp", "Action", "Entity", "Entity ID", "Facility", "Details"]
    q = db.query(AuditLog)
    if facility_id:
        q = q.filter(AuditLog.facility_id == facility_id)
    if start_date:
        q = q.filter(AuditLog.created_at >= datetime.combine(start_date, time.min, tzinfo=timezone.utc))
    if end_date:
        q = q.filter(AuditLog.created_at <= datetime.combine(end_date, time.max, tzinfo=timezone.utc))
    rows = [
        [
            a.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            a.action,
            a.entity_type,
            a.entity_id or "-",
            facilities[a.facility_id].name if a.facility_id and a.facility_id in facilities else "Network",
            a.details_json[:80],
        ]
        for a in q.order_by(AuditLog.created_at.desc()).limit(250).all()
    ]
    return title, cols, rows


def export_report_csv(title: str, cols: List[str], rows: List[List[Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([title])
    writer.writerow(cols)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def export_report_pdf(title: str, cols: List[str], rows: List[List[Any]]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), topMargin=28, bottomMargin=28, leftMargin=24, rightMargin=24)
    styles = getSampleStyleSheet()
    cell_style = styles["Normal"].clone("TableCell")
    cell_style.fontSize = 7.2
    cell_style.leading = 9
    header_style = styles["Normal"].clone("TableHeader")
    header_style.fontName = "Helvetica-Bold"
    header_style.fontSize = 7.5
    header_style.leading = 9.5
    header_style.textColor = colors.whitesmoke

    elements = [
        Paragraph(f"<b>MediSync AI — {title}</b>", styles["Title"]),
        Paragraph(f"Generated on {date.today().isoformat()} (Simulated Operational Decision-Support Data)", styles["Normal"]),
        Spacer(1, 12),
    ]
    printable_width = landscape(letter)[0] - 48
    col_width = printable_width / max(1, len(cols))
    table_data = [[Paragraph(str(c), header_style) for c in cols]] + [
        [Paragraph(str(c).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), cell_style) for c in r]
        for r in rows[:150]
    ]
    table = Table(table_data, colWidths=[col_width] * len(cols), repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f2942")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)
    return buf.getvalue()
