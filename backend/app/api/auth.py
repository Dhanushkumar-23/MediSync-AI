"""Authentication and User Management API routes."""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.security import (
    ROLE_FACILITY_ADMIN,
    ROLE_SUPER_ADMIN,
    create_access_token,
    get_password_hash,
    validate_password_strength,
    verify_password,
)
from app.models.auth import Role, User
from app.schemas.auth import (
    LoginRequest,
    PaginatedUsers,
    ProfileUpdate,
    RoleOut,
    TokenResponse,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services.audit import log_audit

router = APIRouter(tags=["Authentication & Users"])
settings = get_settings()


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.assigned_facility))
        .filter((User.username == payload.username) | (User.email == payload.username))
        .first()
    )
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account has been deactivated.",
        )

    user.last_login_at = datetime.now(timezone.utc)
    log_audit(
        db,
        user_id=user.id,
        action="user_login",
        entity_type="user",
        entity_id=user.id,
        facility_id=user.assigned_facility_id,
        details={"username": user.username, "role": user.role.name},
    )
    db.commit()
    db.refresh(user)

    token = create_access_token({"sub": str(user.id), "role": user.role.name})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserOut.model_validate(user),
    )


@router.post("/auth/logout")
def logout(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    log_audit(
        db,
        user_id=current_user.id,
        action="user_logout",
        entity_type="user",
        entity_id=current_user.id,
        facility_id=current_user.assigned_facility_id,
    )
    db.commit()
    return {"message": "Logged out successfully."}


@router.get("/auth/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


@router.put("/auth/me", response_model=UserOut)
def update_profile(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name
    if payload.phone is not None:
        current_user.phone = payload.phone
    if payload.new_password is not None:
        if not payload.current_password or not verify_password(payload.current_password, current_user.hashed_password):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        err = validate_password_strength(payload.new_password)
        if err:
            raise HTTPException(status_code=400, detail=err)
        current_user.hashed_password = get_password_hash(payload.new_password)
    db.commit()
    db.refresh(current_user)
    return UserOut.model_validate(current_user)


@router.get("/roles", response_model=List[RoleOut])
def list_roles(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(Role).order_by(Role.id).all()


@router.get("/users", response_model=PaginatedUsers)
def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    role_name: Optional[str] = None,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN])),
    db: Session = Depends(get_db),
):
    q = db.query(User).options(joinedload(User.role), joinedload(User.assigned_facility))
    if current_user.role.name == ROLE_FACILITY_ADMIN and current_user.assigned_facility_id:
        q = q.filter(User.assigned_facility_id == current_user.assigned_facility_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter((User.username.ilike(like)) | (User.full_name.ilike(like)) | (User.email.ilike(like)))
    if role_name:
        q = q.join(Role).filter(Role.name == role_name)

    total = q.count()
    items = q.order_by(User.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    return PaginatedUsers(
        items=[UserOut.model_validate(u) for u in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreate,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN])),
    db: Session = Depends(get_db),
):
    err = validate_password_strength(payload.password)
    if err:
        raise HTTPException(status_code=400, detail=err)

    role = db.query(Role).filter(Role.name == payload.role_name).first()
    if not role:
        raise HTTPException(status_code=400, detail=f"Unknown role: {payload.role_name}")

    # Facility admins can only create users inside their own facility and cannot elevate to super_admin
    if current_user.role.name == ROLE_FACILITY_ADMIN:
        if payload.role_name in {ROLE_SUPER_ADMIN, "supply_chain_manager"}:
            raise HTTPException(status_code=403, detail="Facility admins cannot assign network-wide roles.")
        facility_id = current_user.assigned_facility_id
    else:
        facility_id = payload.assigned_facility_id

    if db.query(User).filter((User.username == payload.username) | (User.email == payload.email)).first():
        raise HTTPException(status_code=409, detail="Username or email already exists.")

    u = User(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=get_password_hash(payload.password),
        role_id=role.id,
        assigned_facility_id=facility_id,
        phone=payload.phone,
        is_active=True,
    )
    db.add(u)
    db.flush()
    log_audit(
        db,
        user_id=current_user.id,
        action="user_created",
        entity_type="user",
        entity_id=u.id,
        facility_id=facility_id,
        details={"username": u.username, "role": role.name},
    )
    db.commit()
    return db.query(User).options(joinedload(User.role), joinedload(User.assigned_facility)).filter(User.id == u.id).first()


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    current_user: User = Depends(require_roles([ROLE_SUPER_ADMIN, ROLE_FACILITY_ADMIN])),
    db: Session = Depends(get_db),
):
    u = db.query(User).options(joinedload(User.role), joinedload(User.assigned_facility)).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="User not found.")

    if current_user.role.name == ROLE_FACILITY_ADMIN and u.assigned_facility_id != current_user.assigned_facility_id:
        raise HTTPException(status_code=403, detail="Cannot edit users outside your facility.")

    if payload.email is not None:
        u.email = payload.email
    if payload.full_name is not None:
        u.full_name = payload.full_name
    if payload.phone is not None:
        u.phone = payload.phone
    if payload.is_active is not None:
        u.is_active = payload.is_active
    if payload.assigned_facility_id is not None and current_user.role.name == ROLE_SUPER_ADMIN:
        u.assigned_facility_id = payload.assigned_facility_id
    if payload.role_name is not None:
        if current_user.role.name == ROLE_FACILITY_ADMIN and payload.role_name in {ROLE_SUPER_ADMIN, "supply_chain_manager"}:
            raise HTTPException(status_code=403, detail="Cannot assign network-wide role.")
        role = db.query(Role).filter(Role.name == payload.role_name).first()
        if not role:
            raise HTTPException(status_code=400, detail="Invalid role name.")
        u.role_id = role.id
    if payload.password is not None:
        err = validate_password_strength(payload.password)
        if err:
            raise HTTPException(status_code=400, detail=err)
        u.hashed_password = get_password_hash(payload.password)

    log_audit(
        db,
        user_id=current_user.id,
        action="user_updated",
        entity_type="user",
        entity_id=u.id,
        facility_id=u.assigned_facility_id,
    )
    db.commit()
    return db.query(User).options(joinedload(User.role), joinedload(User.assigned_facility)).filter(User.id == u.id).first()
