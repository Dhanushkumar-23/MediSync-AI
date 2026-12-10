"""Pydantic schemas for facilities and transport routes."""
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field


FACILITY_TYPES = [
    "Government hospital",
    "Private hospital",
    "Primary health centre",
    "Community health centre",
    "Medical warehouse",
    "Central distribution centre",
]


class FacilityBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=180)
    facility_type: str
    address: str = Field(..., min_length=3, max_length=255)
    city: str = Field(..., min_length=2, max_length=100)
    state: str = Field(default="Maharashtra", max_length=100)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    contact_person: str = Field(..., min_length=2, max_length=120)
    contact_phone: str = Field(..., min_length=5, max_length=40)
    contact_email: EmailStr
    storage_capacity: int = Field(default=10000, gt=0)
    cold_storage_capacity: int = Field(default=2000, ge=0)
    operating_status: str = Field(default="active")


class FacilityCreate(FacilityBase):
    pass


class FacilityUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=180)
    facility_type: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    contact_person: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[EmailStr] = None
    storage_capacity: Optional[int] = Field(None, gt=0)
    cold_storage_capacity: Optional[int] = Field(None, ge=0)
    operating_status: Optional[str] = None
    is_active: Optional[bool] = None


class FacilitySummaryStats(BaseModel):
    total_units: int = 0
    usable_units: int = 0
    reserved_units: int = 0
    active_batches: int = 0
    near_expiry_batches: int = 0
    critical_stockouts: int = 0
    high_stockouts: int = 0
    surplus_medicines: int = 0
    utilization_pct: float = 0.0


class AssignedAdminBrief(BaseModel):
    id: int
    username: str
    full_name: str
    email: str
    role_name: str


class FacilityOut(FacilityBase):
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    stats: Optional[FacilitySummaryStats] = None
    assigned_administrators: List[AssignedAdminBrief] = []

    model_config = {"from_attributes": True}


class TransportDetailOut(BaseModel):
    id: int
    from_facility_id: int
    to_facility_id: int
    from_facility_name: Optional[str] = None
    to_facility_name: Optional[str] = None
    distance_km: float
    estimated_travel_hours: float
    transport_cost_per_unit: float
    fixed_dispatch_cost: float
    cold_chain_supported: bool
    max_travel_hours_allowed: float
    is_active: bool

    model_config = {"from_attributes": True}


class PaginatedFacilities(BaseModel):
    items: List[FacilityOut]
    total: int
    page: int
    page_size: int
