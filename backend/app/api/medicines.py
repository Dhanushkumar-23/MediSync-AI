"""Medicine Master Catalogue, Categories, and Suppliers API routes."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.security import ROLE_FACILITY_ADMIN, ROLE_PHARMACIST, ROLE_SUPER_ADMIN
from app.models.auth import User
from app.models.medicine import Medicine, MedicineCategory, Supplier
from app.schemas.medicine import (
    CategoryOut,
    MedicineCreate,
    MedicineOut,
    MedicineUpdate,
    PaginatedMedicines,
    SupplierOut,
)
from app.services.audit import log_audit

router = APIRouter(tags=["Medicine Catalogue"])


@router.get("/medicines/categories", response_model=List[CategoryOut])
def list_categories(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(MedicineCategory).order_by(MedicineCategory.name.asc()).all()


@router.get("/suppliers", response_model=List[SupplierOut])
def list_suppliers(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Supplier).filter(Supplier.is_active == True).order_by(Supplier.name.asc()).all()


@router.get("/medicines", response_model=PaginatedMedicines)
def list_medicines(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    criticality: Optional[str] = None,
    sort_by: str = Query("generic_name"),
    include_inactive: bool = False,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Medicine).options(joinedload(Medicine.category), joinedload(Medicine.approved_supplier))
    if not include_inactive:
        q = q.filter(Medicine.is_active == True)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(
            (Medicine.generic_name.ilike(like))
            | (Medicine.brand_name.ilike(like))
            | (Medicine.generic_code.ilike(like))
        )
    if category_id:
        q = q.filter(Medicine.category_id == category_id)
    if criticality:
        q = q.filter(Medicine.criticality == criticality)

    sort_col = {
        "generic_name": Medicine.generic_name.asc(),
        "criticality": Medicine.criticality.asc(),
        "unit_cost": Medicine.unit_cost.desc(),
        "code": Medicine.generic_code.asc(),
    }.get(sort_by, Medicine.generic_name.asc())

    total = q.count()
    items = q.order_by(sort_col).offset((page - 1) * page_size).limit(page_size).all()
    return PaginatedMedicines(
        items=[MedicineOut.model_validate(m) for m in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/medicines", response_model=MedicineOut, status_code=201)
def create_medicine(
    payload: MedicineCreate,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST])),
    db: Session = Depends(get_db),
):
    # Prevent duplicate medicine master specifications
    dup_spec = (
        db.query(Medicine)
        .filter(
            Medicine.generic_name.ilike(payload.generic_name.strip()),
            Medicine.strength.ilike(payload.strength.strip()),
            Medicine.dosage_form.ilike(payload.dosage_form.strip()),
            Medicine.unit_of_measure.ilike(payload.unit_of_measure.strip()),
        )
        .first()
    )
    if dup_spec:
        raise HTTPException(
            status_code=409,
            detail="A medicine master record with the same generic name, strength, dosage form, and unit already exists.",
        )
    if db.query(Medicine).filter(Medicine.generic_code == payload.generic_code).first():
        raise HTTPException(status_code=409, detail=f"Generic code '{payload.generic_code}' already exists.")

    med = Medicine(**payload.model_dump(), is_active=True)
    db.add(med)
    db.flush()
    log_audit(
        db,
        user_id=current_user.id,
        action="medicine_created",
        entity_type="medicine",
        entity_id=med.id,
        details={"generic_code": med.generic_code, "generic_name": med.generic_name},
    )
    db.commit()
    return (
        db.query(Medicine)
        .options(joinedload(Medicine.category), joinedload(Medicine.approved_supplier))
        .filter(Medicine.id == med.id)
        .first()
    )


@router.put("/medicines/{medicine_id}", response_model=MedicineOut)
def update_medicine(
    medicine_id: int,
    payload: MedicineUpdate,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN, ROLE_PHARMACIST])),
    db: Session = Depends(get_db),
):
    med = db.query(Medicine).filter(Medicine.id == medicine_id).first()
    if not med:
        raise HTTPException(status_code=404, detail="Medicine not found.")
    data = payload.model_dump(exclude_unset=True)

    # Check for duplicate medicine specification if key spec fields are updated
    new_gname = (data.get("generic_name") or med.generic_name).strip()
    new_strength = (data.get("strength") or med.strength).strip()
    new_form = (data.get("dosage_form") or med.dosage_form).strip()
    new_uom = (data.get("unit_of_measure") or med.unit_of_measure).strip()
    dup_spec = (
        db.query(Medicine)
        .filter(
            Medicine.id != med.id,
            Medicine.generic_name.ilike(new_gname),
            Medicine.strength.ilike(new_strength),
            Medicine.dosage_form.ilike(new_form),
            Medicine.unit_of_measure.ilike(new_uom),
        )
        .first()
    )
    if dup_spec:
        raise HTTPException(
            status_code=409,
            detail="Another medicine master record with the same generic name, strength, dosage form, and unit already exists.",
        )

    for k, v in data.items():
        setattr(med, k, v)
    log_audit(
        db,
        user_id=current_user.id,
        action="medicine_updated",
        entity_type="medicine",
        entity_id=med.id,
        details=data,
    )
    db.commit()
    return (
        db.query(Medicine)
        .options(joinedload(Medicine.category), joinedload(Medicine.approved_supplier))
        .filter(Medicine.id == med.id)
        .first()
    )
