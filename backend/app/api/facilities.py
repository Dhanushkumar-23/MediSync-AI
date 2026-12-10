"""Facility Management and Network Transport API routes."""
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import assert_facility_access, get_current_user, require_roles
from app.core.security import ROLE_FACILITY_ADMIN, ROLE_SUPER_ADMIN
from app.models.auth import User
from app.models.facility import Facility, FacilityTransportDetail
from app.models.intelligence import StockoutPrediction
from app.models.inventory import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.facility import (
    FACILITY_TYPES,
    AssignedAdminBrief,
    FacilityCreate,
    FacilityOut,
    FacilitySummaryStats,
    FacilityUpdate,
    PaginatedFacilities,
    TransportDetailOut,
)
from app.services.audit import log_audit

router = APIRouter(tags=["Facilities"])


def _compute_facility_stats(db: Session, fac: Facility) -> FacilitySummaryStats:
    today = date.today()
    batches = (
        db.query(InventoryBatch)
        .filter(InventoryBatch.facility_id == fac.id, InventoryBatch.current_quantity > 0)
        .all()
    )
    active = [b for b in batches if b.status == "active" and b.expiry_date >= today]
    total_units = sum(b.current_quantity for b in active)
    usable_units = sum(b.usable_available_quantity for b in active)
    reserved_units = sum(b.reserved_quantity for b in active)
    near_exp = sum(1 for b in active if (b.expiry_date - today).days <= 30)

    preds = db.query(StockoutPrediction).filter(StockoutPrediction.facility_id == fac.id).all()
    meds = {m.id: m for m in db.query(Medicine).all()}
    crit = sum(1 for p in preds if p.risk_level == "critical")
    high = sum(1 for p in preds if p.risk_level == "high")
    surplus = sum(
        1 for p in preds
        if p.medicine_id in meds and p.current_usable_stock > meds[p.medicine_id].default_safety_stock + int(round(p.avg_daily_consumption * 7))
    )
    return FacilitySummaryStats(
        total_units=total_units,
        usable_units=usable_units,
        reserved_units=reserved_units,
        active_batches=len(active),
        near_expiry_batches=near_exp,
        critical_stockouts=crit,
        high_stockouts=high,
        surplus_medicines=surplus,
        utilization_pct=round((total_units / max(1, fac.storage_capacity)) * 100.0, 1),
    )


def _to_facility_out(db: Session, fac: Facility) -> FacilityOut:
    fo = FacilityOut.model_validate(fac)
    fo.stats = _compute_facility_stats(db, fac)
    assigned = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.assigned_facility_id == fac.id, User.is_active == True)
        .all()
    )
    fo.assigned_administrators = [
        AssignedAdminBrief(
            id=u.id,
            username=u.username,
            full_name=u.full_name,
            email=u.email,
            role_name=u.role.display_name if u.role else "",
        )
        for u in assigned
    ]
    return fo


@router.get("/facilities", response_model=PaginatedFacilities)
def list_facilities(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    search: Optional[str] = None,
    facility_type: Optional[str] = None,
    include_inactive: bool = False,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Facility)
    if not include_inactive:
        q = q.filter(Facility.is_active == True)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((Facility.name.ilike(like)) | (Facility.city.ilike(like)) | (Facility.code.ilike(like)))
    if facility_type:
        q = q.filter(Facility.facility_type == facility_type)

    total = q.count()
    facilities = q.order_by(Facility.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    out = [_to_facility_out(db, f) for f in facilities]

    return PaginatedFacilities(items=out, total=total, page=page, page_size=page_size)


@router.get("/facilities/types", response_model=List[str])
def get_facility_types(_user: User = Depends(get_current_user)):
    return FACILITY_TYPES


@router.get("/facilities/transport-routes", response_model=List[TransportDetailOut])
def list_transport_routes(
    from_facility_id: Optional[int] = None,
    to_facility_id: Optional[int] = None,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(FacilityTransportDetail).filter(FacilityTransportDetail.is_active == True)
    if from_facility_id:
        q = q.filter(FacilityTransportDetail.from_facility_id == from_facility_id)
    if to_facility_id:
        q = q.filter(FacilityTransportDetail.to_facility_id == to_facility_id)
    facs = {f.id: f.name for f in db.query(Facility).all()}
    routes = q.all()
    return [
        TransportDetailOut(
            id=r.id,
            from_facility_id=r.from_facility_id,
            to_facility_id=r.to_facility_id,
            from_facility_name=facs.get(r.from_facility_id),
            to_facility_name=facs.get(r.to_facility_id),
            distance_km=r.distance_km,
            estimated_travel_hours=r.estimated_travel_hours,
            transport_cost_per_unit=float(r.transport_cost_per_unit),
            fixed_dispatch_cost=float(r.fixed_dispatch_cost),
            cold_chain_supported=r.cold_chain_supported,
            max_travel_hours_allowed=r.max_travel_hours_allowed,
            is_active=r.is_active,
        )
        for r in routes
    ]


@router.post("/facilities", response_model=FacilityOut, status_code=201)
def create_facility(
    payload: FacilityCreate,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN])),
    db: Session = Depends(get_db),
):
    if payload.facility_type not in FACILITY_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid facility_type. Must be one of {FACILITY_TYPES}")
    if db.query(Facility).filter(Facility.code == payload.code).first():
        raise HTTPException(status_code=409, detail=f"Facility code '{payload.code}' already exists.")

    fac = Facility(**payload.model_dump(), is_active=True)
    db.add(fac)
    db.flush()
    log_audit(
        db,
        user_id=current_user.id,
        action="facility_created",
        entity_type="facility",
        entity_id=fac.id,
        facility_id=fac.id,
        details={"code": fac.code, "name": fac.name},
    )
    db.commit()
    db.refresh(fac)
    return _to_facility_out(db, fac)


@router.get("/facilities/{facility_id}", response_model=FacilityOut)
def get_facility(
    facility_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    fac = db.query(Facility).filter(Facility.id == facility_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Facility not found.")
    fo = FacilityOut.model_validate(fac)
    fo.stats = _compute_facility_stats(db, fac)
    return fo


@router.put("/facilities/{facility_id}", response_model=FacilityOut)
def update_facility(
    facility_id: int,
    payload: FacilityUpdate,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN])),
    db: Session = Depends(get_db),
):
    assert_facility_access(current_user, facility_id, write=True)
    fac = db.query(Facility).filter(Facility.id == facility_id).first()
    if not fac:
        raise HTTPException(status_code=404, detail="Facility not found.")

    data = payload.model_dump(exclude_unset=True)
    if "facility_type" in data and data["facility_type"] not in FACILITY_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid facility_type. Must be one of {FACILITY_TYPES}")
    for k, v in data.items():
        setattr(fac, k, v)

    log_audit(
        db,
        user_id=current_user.id,
        action="facility_updated",
        entity_type="facility",
        entity_id=fac.id,
        facility_id=fac.id,
        details=data,
    )
    db.commit()
    db.refresh(fac)
    return _to_facility_out(db, fac)
