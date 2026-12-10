"""Analytics, AI Assistant, Reports, Demo Scenario, Notifications, Audit Logs, and Settings API routes."""
from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.analytics.dashboard import get_dashboard_analytics, get_facility_comparison
from app.analytics.reports import REPORT_TYPES, build_report_data, export_report_csv, export_report_pdf
from app.assistant.engine import answer_assistant_query
from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.security import (
    ROLE_FACILITY_ADMIN,
    ROLE_PHARMACIST,
    ROLE_SUPER_ADMIN,
    ROLE_SUPPLY_CHAIN_MANAGER,
)
from app.models.auth import User
from app.models.facility import Facility
from app.models.intelligence import ExpiryRisk, RedistributionRecommendation, StockoutPrediction
from app.models.inventory import ConsumptionRecord, InventoryBatch
from app.models.medicine import Medicine
from app.models.system import AuditLog, Notification, SystemSetting
from app.models.transfer import TransferRequest
from app.schemas.assistant import (
    AssistantQueryRequest,
    AssistantQueryResponse,
    AuditLogOut,
    NotificationOut,
    SystemSettingOut,
    SystemSettingUpdate,
)
from app.services.audit import log_audit
from app.simulation.seed import seed_database

router = APIRouter(tags=["Analytics, Assistant, Reports & System"])


@router.get("/analytics/dashboard")
def dashboard_analytics(
    facility_id: Optional[int] = None,
    category_id: Optional[int] = None,
    days: int = Query(30, ge=7, le=180),
    search: Optional[str] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_dashboard_analytics(
        db,
        facility_id=facility_id,
        category_id=category_id,
        days=days,
        search=search,
    )


@router.get("/analytics/consumption")
def consumption_analytics(
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    days: int = Query(30, ge=7, le=180),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    start = date.today() - timedelta(days=days)
    q = db.query(
        ConsumptionRecord.consumption_date,
        func.sum(ConsumptionRecord.quantity_consumed),
    ).filter(ConsumptionRecord.consumption_date >= start)
    if facility_id:
        q = q.filter(ConsumptionRecord.facility_id == facility_id)
    if medicine_id:
        q = q.filter(ConsumptionRecord.medicine_id == medicine_id)
    rows = q.group_by(ConsumptionRecord.consumption_date).order_by(ConsumptionRecord.consumption_date.asc()).all()
    return {
        "days": days,
        "series": [{"date": r[0].isoformat(), "quantity": int(r[1])} for r in rows],
        "total_consumed": sum(int(r[1]) for r in rows),
    }


@router.get("/analytics/facility-comparison")
def facility_comparison(
    facility_ids: Optional[str] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    parsed_ids = None
    if facility_ids:
        try:
            parsed_ids = [int(x.strip()) for x in facility_ids.split(",") if x.strip()]
        except ValueError:
            raise HTTPException(status_code=400, detail="facility_ids must be comma-separated integers.")
    return get_facility_comparison(db, facility_ids=parsed_ids)


@router.post("/assistant/query", response_model=AssistantQueryResponse)
def assistant_query(
    payload: AssistantQueryRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return answer_assistant_query(db, query=payload.query, facility_id=payload.facility_id)


@router.get("/reports/types")
def list_report_types(_user: User = Depends(get_current_user)):
    return [{"type": k, "title": v} for k, v in REPORT_TYPES.items()]


@router.get("/reports/{report_type}")
def get_or_export_report(
    report_type: str,
    format: str = Query("json", pattern="^(json|csv|pdf)$"),
    facility_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if report_type not in REPORT_TYPES:
        raise HTTPException(status_code=404, detail=f"Unknown report type '{report_type}'.")
    title, cols, rows = build_report_data(
        db,
        report_type,
        facility_id=facility_id,
        start_date=start_date,
        end_date=end_date,
    )
    if format == "csv":
        data = export_report_csv(title, cols, rows)
        return Response(
            content=data,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="medisync_{report_type}.csv"'},
        )
    if format == "pdf":
        data = export_report_pdf(title, cols, rows)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="medisync_{report_type}.pdf"'},
        )
    return {
        "report_type": report_type,
        "title": title,
        "columns": cols,
        "rows": rows,
        "row_count": len(rows),
    }


@router.get("/demo/scenario")
def get_demo_scenario_status(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return live state of the 3-facility demo scenario (Facility A, B, C & Medicine X, Y, Z)."""
    facs = {f.code: f for f in db.query(Facility).filter(Facility.code.in_(["FAC-A", "FAC-B", "FAC-C"])).all()}
    meds = {m.generic_code: m for m in db.query(Medicine).filter(Medicine.generic_code.in_(["MED-X", "MED-Y", "MED-Z"])).all()}

    matrix = []
    for m_code in ["MED-X", "MED-Y", "MED-Z"]:
        med = meds.get(m_code)
        if not med:
            continue
        row = {"medicine_code": m_code, "medicine_name": med.generic_name, "medicine_id": med.id, "facilities": {}}
        for f_code in ["FAC-A", "FAC-B", "FAC-C"]:
            fac = facs.get(f_code)
            if not fac:
                continue
            batches = (
                db.query(InventoryBatch)
                .filter(InventoryBatch.facility_id == fac.id, InventoryBatch.medicine_id == med.id, InventoryBatch.status == "active")
                .all()
            )
            usable = sum(b.usable_available_quantity for b in batches)
            pred = (
                db.query(StockoutPrediction)
                .filter(StockoutPrediction.facility_id == fac.id, StockoutPrediction.medicine_id == med.id)
                .first()
            )
            row["facilities"][f_code] = {
                "facility_id": fac.id,
                "usable_stock": usable,
                "days_remaining": pred.estimated_days_remaining if pred else None,
                "risk_level": pred.risk_level if pred else "unknown",
            }
        matrix.append(row)

    fac_a = facs.get("FAC-A")
    fac_b = facs.get("FAC-B")
    med_x = meds.get("MED-X")

    medx_recs = []
    medx_transfers = []
    medx_expiry_b = []
    if fac_a and fac_b and med_x:
        medx_recs = [
            {
                "id": r.id,
                "recommended_quantity": r.recommended_quantity,
                "status": r.status,
                "priority_score": r.priority_score,
                "explanation": r.explanation,
                "batch_id": r.batch_id,
                "source_facility_id": r.source_facility_id,
                "destination_facility_id": r.destination_facility_id,
                "medicine_id": r.medicine_id,
            }
            for r in db.query(RedistributionRecommendation)
            .filter(
                RedistributionRecommendation.source_facility_id == fac_b.id,
                RedistributionRecommendation.destination_facility_id == fac_a.id,
                RedistributionRecommendation.medicine_id == med_x.id,
            )
            .all()
        ]
        medx_transfers = [
            {
                "id": t.id,
                "transfer_code": t.transfer_code,
                "status": t.status,
                "created_at": t.created_at,
            }
            for t in db.query(TransferRequest)
            .filter(
                TransferRequest.source_facility_id == fac_b.id,
                TransferRequest.destination_facility_id == fac_a.id,
            )
            .order_by(TransferRequest.created_at.desc())
            .all()
        ]
        medx_expiry_b = [
            {
                "batch_id": e.batch_id,
                "days_until_expiry": e.days_until_expiry,
                "quantity_at_risk": e.quantity_at_risk,
                "expiry_bucket": e.expiry_bucket,
            }
            for e in db.query(ExpiryRisk)
            .filter(ExpiryRisk.facility_id == fac_b.id, ExpiryRisk.medicine_id == med_x.id, ExpiryRisk.quantity_at_risk > 0)
            .all()
        ]

    return {
        "matrix": matrix,
        "med_x_recommendations": medx_recs,
        "med_x_transfers": medx_transfers,
        "fac_b_med_x_expiry_risks": medx_expiry_b,
    }


@router.post("/demo/reset")
def reset_demo(
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    summary = seed_database(db, reset=True)
    return {"message": "Demonstration dataset reset to pristine initial state.", "summary": summary}


@router.get("/notifications", response_model=List[NotificationOut])
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Notification)
    if unread_only:
        q = q.filter(Notification.is_read == False)
    return q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit).all()


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    n = db.query(Notification).filter(Notification.id == notification_id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"message": "Notification marked as read."}


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(Notification).filter(Notification.is_read == False).update({"is_read": True})
    db.commit()
    return {"message": "All notifications marked as read."}


@router.get("/audit-logs", response_model=List[AuditLogOut])
def list_audit_logs(
    limit: int = Query(100, ge=1, le=300),
    action: Optional[str] = None,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_SUPPLY_CHAIN_MANAGER])),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog).options(joinedload(AuditLog.user))
    if current_user.role.name == ROLE_FACILITY_ADMIN and current_user.assigned_facility_id:
        q = q.filter(AuditLog.facility_id == current_user.assigned_facility_id)
    if action:
        q = q.filter(AuditLog.action == action)
    rows = q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
    return [
        AuditLogOut(
            id=r.id,
            user_id=r.user_id,
            username=r.user.username if r.user else "system",
            user_full_name=r.user.full_name if r.user else "System",
            action=r.action,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            facility_id=r.facility_id,
            details_json=r.details_json,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/settings", response_model=List[SystemSettingOut])
def list_settings(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(SystemSetting).order_by(SystemSetting.key.asc()).all()


@router.put("/settings/{key}", response_model=SystemSettingOut)
def update_setting(
    key: str,
    payload: SystemSettingUpdate,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN])),
    db: Session = Depends(get_db),
):
    setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if not setting:
        raise HTTPException(status_code=404, detail=f"Setting '{key}' not found.")
    if setting.value_type == "int":
        try:
            parsed = int(payload.value)
        except ValueError:
            raise HTTPException(status_code=400, detail="Value must be an integer.")
        if parsed <= 0:
            raise HTTPException(status_code=400, detail="Value must be a positive integer.")
    setting.value = payload.value
    setting.updated_by_id = current_user.id
    log_audit(
        db,
        user_id=current_user.id,
        action="setting_updated",
        entity_type="system_setting",
        entity_id=setting.id,
        details={"key": key, "value": payload.value},
    )
    db.commit()
    db.refresh(setting)
    return setting
