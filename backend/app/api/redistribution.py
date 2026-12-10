"""Smart Redistribution Recommendations API routes."""
import json
from typing import List, Optional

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
from app.models.auth import User
from app.models.intelligence import RedistributionRecommendation
from app.optimization.redistribution import generate_redistribution_recommendations
from app.schemas.intelligence import RedistributionRecommendationOut
from app.services.audit import log_audit

router = APIRouter(tags=["Redistribution"])


def _to_rec_out(r: RedistributionRecommendation) -> RedistributionRecommendationOut:
    try:
        breakdown = json.loads(r.scoring_breakdown_json or "{}")
    except Exception:
        breakdown = {}
    return RedistributionRecommendationOut(
        id=r.id,
        source_facility_id=r.source_facility_id,
        source_facility_name=r.source_facility.name if r.source_facility else str(r.source_facility_id),
        source_facility_code=r.source_facility.code if r.source_facility else "",
        destination_facility_id=r.destination_facility_id,
        destination_facility_name=r.destination_facility.name if r.destination_facility else str(r.destination_facility_id),
        destination_facility_code=r.destination_facility.code if r.destination_facility else "",
        medicine_id=r.medicine_id,
        medicine_name=r.medicine.generic_name if r.medicine else str(r.medicine_id),
        generic_code=r.medicine.generic_code if r.medicine else "",
        strength=r.medicine.strength if r.medicine else "",
        dosage_form=r.medicine.dosage_form if r.medicine else "",
        criticality=r.medicine.criticality if r.medicine else "essential",
        batch_id=r.batch_id,
        batch_number=r.batch.batch_number if r.batch else str(r.batch_id),
        donor_available_quantity=r.donor_available_quantity,
        recommended_quantity=r.recommended_quantity,
        destination_stock_before=r.destination_stock_before,
        destination_days_before=r.destination_days_before,
        destination_days_after=r.destination_days_after,
        expected_destination_shortage_date=r.expected_destination_shortage_date,
        distance_km=r.distance_km,
        estimated_travel_hours=r.estimated_travel_hours,
        estimated_transport_cost=float(r.estimated_transport_cost),
        batch_expiry_date=r.batch_expiry_date,
        expiry_risk_units_saved=r.expiry_risk_units_saved,
        priority_score=r.priority_score,
        risk_reduction_pct=r.risk_reduction_pct,
        status=r.status,
        explanation=r.explanation,
        scoring_breakdown=breakdown,
        generated_at=r.generated_at,
    )


@router.get("/redistribution/recommendations", response_model=List[RedistributionRecommendationOut])
def list_recommendations(
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    status: Optional[str] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(RedistributionRecommendation).options(
        joinedload(RedistributionRecommendation.source_facility),
        joinedload(RedistributionRecommendation.destination_facility),
        joinedload(RedistributionRecommendation.medicine),
        joinedload(RedistributionRecommendation.batch),
    )
    if facility_id:
        q = q.filter(
            (RedistributionRecommendation.source_facility_id == facility_id)
            | (RedistributionRecommendation.destination_facility_id == facility_id)
        )
    if medicine_id:
        q = q.filter(RedistributionRecommendation.medicine_id == medicine_id)
    if status:
        q = q.filter(RedistributionRecommendation.status == status)

    recs = q.order_by(RedistributionRecommendation.priority_score.desc(), RedistributionRecommendation.id.asc()).all()
    return [_to_rec_out(r) for r in recs]


@router.post("/redistribution/generate", response_model=List[RedistributionRecommendationOut])
def generate_recommendations(
    horizon_days: Optional[int] = None,
    current_user: User = Depends(
        require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPPLY_CHAIN_MANAGER])
    ),
    db: Session = Depends(get_db),
):
    recs = generate_redistribution_recommendations(db, planning_horizon_days=horizon_days)
    log_audit(
        db,
        user_id=current_user.id,
        action="redistribution_generated",
        entity_type="redistribution_recommendation",
        details={"count": len(recs)},
    )
    db.commit()
    return list_recommendations(status="recommended", _user=current_user, db=db)


@router.get("/redistribution/{recommendation_id}", response_model=RedistributionRecommendationOut)
def get_recommendation(
    recommendation_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r = (
        db.query(RedistributionRecommendation)
        .options(
            joinedload(RedistributionRecommendation.source_facility),
            joinedload(RedistributionRecommendation.destination_facility),
            joinedload(RedistributionRecommendation.medicine),
            joinedload(RedistributionRecommendation.batch),
        )
        .filter(RedistributionRecommendation.id == recommendation_id)
        .first()
    )
    if not r:
        raise HTTPException(status_code=404, detail="Redistribution recommendation not found.")
    return _to_rec_out(r)
