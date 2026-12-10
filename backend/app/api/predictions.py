"""Predictive Stockout & Expiry Intelligence API routes."""
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.analytics.expiry import run_expiry_intelligence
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
from app.models.intelligence import ExpiryRisk, StockoutPrediction
from app.schemas.intelligence import (
    DailyForecastPoint,
    ExpiryRiskOut,
    PredictionRunRequest,
    StockoutPredictionOut,
)
from app.services.audit import log_audit

router = APIRouter(tags=["Predictions & Expiry Intelligence"])


def _to_pred_out(p: StockoutPrediction) -> StockoutPredictionOut:
    series = []
    if p.forecast and p.forecast.daily_series_json:
        try:
            series = [DailyForecastPoint(**pt) for pt in json.loads(p.forecast.daily_series_json)]
        except Exception:
            series = []
    return StockoutPredictionOut(
        id=p.id,
        facility_id=p.facility_id,
        facility_name=p.facility.name if p.facility else str(p.facility_id),
        facility_code=p.facility.code if p.facility else "",
        medicine_id=p.medicine_id,
        medicine_name=p.medicine.generic_name if p.medicine else str(p.medicine_id),
        generic_code=p.medicine.generic_code if p.medicine else "",
        criticality=p.medicine.criticality if p.medicine else "essential",
        current_usable_stock=p.current_usable_stock,
        reserved_stock=p.reserved_stock,
        incoming_stock=p.incoming_stock,
        avg_daily_consumption=round(p.avg_daily_consumption, 2),
        forecast_demand_7d=round(p.forecast_demand_7d, 1),
        forecast_demand_15d=round(p.forecast_demand_15d, 1),
        forecast_demand_30d=round(p.forecast_demand_30d, 1),
        estimated_days_remaining=p.estimated_days_remaining,
        predicted_stockout_date=p.predicted_stockout_date,
        risk_level=p.risk_level,
        forecast_method=p.forecast_method,
        uncertainty_note=p.uncertainty_note,
        observation_count=p.observation_count,
        is_insufficient_data=p.is_insufficient_data,
        recommended_action=p.recommended_action,
        mae=p.forecast.mae if p.forecast else None,
        rmse=p.forecast.rmse if p.forecast else None,
        daily_series=series,
        generated_at=p.generated_at,
    )


@router.get("/predictions/stockouts", response_model=List[StockoutPredictionOut])
def list_stockout_predictions(
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    risk_level: Optional[str] = None,
    horizon_days: Optional[int] = Query(None, ge=1, le=90),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(StockoutPrediction).options(
        joinedload(StockoutPrediction.facility),
        joinedload(StockoutPrediction.medicine),
        joinedload(StockoutPrediction.forecast),
    )
    if facility_id:
        q = q.filter(StockoutPrediction.facility_id == facility_id)
    if medicine_id:
        q = q.filter(StockoutPrediction.medicine_id == medicine_id)
    if risk_level:
        q = q.filter(StockoutPrediction.risk_level == risk_level)
    if horizon_days is not None:
        q = q.filter(
            StockoutPrediction.estimated_days_remaining != None,
            StockoutPrediction.estimated_days_remaining <= horizon_days,
        )

    preds = q.all()
    risk_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    preds.sort(
        key=lambda p: (
            risk_order.get(p.risk_level, 3),
            p.estimated_days_remaining if p.estimated_days_remaining is not None else 999.0,
        )
    )
    return [_to_pred_out(p) for p in preds]


@router.get("/predictions/stockouts/{prediction_id}", response_model=StockoutPredictionOut)
def get_stockout_prediction_detail(
    prediction_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p = (
        db.query(StockoutPrediction)
        .options(
            joinedload(StockoutPrediction.facility),
            joinedload(StockoutPrediction.medicine),
            joinedload(StockoutPrediction.forecast),
        )
        .filter(StockoutPrediction.id == prediction_id)
        .first()
    )
    if not p:
        raise HTTPException(status_code=404, detail="Prediction record not found.")
    return _to_pred_out(p)


@router.post("/predictions/run")
def run_predictions_endpoint(
    payload: PredictionRunRequest = PredictionRunRequest(),
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    preds = run_stockout_predictions(
        db,
        facility_id=payload.facility_id,
        medicine_id=payload.medicine_id,
        method=payload.method,
    )
    exps = run_expiry_intelligence(
        db,
        facility_id=payload.facility_id,
        medicine_id=payload.medicine_id,
    )
    log_audit(
        db,
        user_id=current_user.id,
        action="predictions_executed",
        entity_type="prediction",
        facility_id=payload.facility_id,
        details={"method": payload.method, "predictions_count": len(preds), "expiry_count": len(exps)},
    )
    db.commit()
    return {
        "message": "Forecasting, stockout predictions, and expiry intelligence recalculated.",
        "predictions_generated": len(preds),
        "expiry_batches_analyzed": len(exps),
    }


@router.get("/predictions/expiry", response_model=List[ExpiryRiskOut])
def list_expiry_risks(
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    bucket: Optional[str] = None,
    only_at_risk: bool = False,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ExpiryRisk).options(
        joinedload(ExpiryRisk.batch),
        joinedload(ExpiryRisk.facility),
        joinedload(ExpiryRisk.medicine),
    )
    if facility_id:
        q = q.filter(ExpiryRisk.facility_id == facility_id)
    if medicine_id:
        q = q.filter(ExpiryRisk.medicine_id == medicine_id)
    if bucket:
        q = q.filter(ExpiryRisk.expiry_bucket == bucket)
    if only_at_risk:
        q = q.filter(ExpiryRisk.quantity_at_risk > 0)

    risks = q.order_by(ExpiryRisk.days_until_expiry.asc()).all()
    return [
        ExpiryRiskOut(
            id=e.id,
            batch_id=e.batch_id,
            batch_number=e.batch.batch_number if e.batch else str(e.batch_id),
            facility_id=e.facility_id,
            facility_name=e.facility.name if e.facility else str(e.facility_id),
            facility_code=e.facility.code if e.facility else "",
            medicine_id=e.medicine_id,
            medicine_name=e.medicine.generic_name if e.medicine else str(e.medicine_id),
            generic_code=e.medicine.generic_code if e.medicine else "",
            expiry_date=e.batch.expiry_date if e.batch else None,
            days_until_expiry=e.days_until_expiry,
            expiry_bucket=e.expiry_bucket,
            current_usable_quantity=e.current_usable_quantity,
            expected_consumed_before_expiry=e.expected_consumed_before_expiry,
            quantity_at_risk=e.quantity_at_risk,
            potential_wastage_value=float(e.potential_wastage_value),
            is_transfer_eligible=e.is_transfer_eligible,
            ineligibility_reason=e.ineligibility_reason,
            recommended_action=e.recommended_action,
            generated_at=e.generated_at,
        )
        for e in risks
    ]
