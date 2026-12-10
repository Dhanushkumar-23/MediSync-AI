"""Pydantic schemas for medicine categories, suppliers, and medicine master catalogue."""
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class CategoryOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None

    model_config = {"from_attributes": True}


class SupplierOut(BaseModel):
    id: int
    code: str
    name: str
    contact_person: str
    email: str
    phone: str
    city: str
    default_lead_time_days: int
    reliability_score: float
    is_active: bool

    model_config = {"from_attributes": True}


class MedicineBase(BaseModel):
    generic_code: str = Field(..., min_length=2, max_length=40)
    generic_name: str = Field(..., min_length=2, max_length=160)
    brand_name: str = Field(..., min_length=1, max_length=160)
    category_id: int
    strength: str = Field(..., min_length=1, max_length=60)
    dosage_form: str = Field(..., min_length=1, max_length=60)
    unit_of_measure: str = Field(..., min_length=1, max_length=40)
    storage_requirement: str = Field(default="room_temp")
    criticality: str = Field(default="essential")
    min_stock_threshold: int = Field(default=20, ge=0)
    default_safety_stock: int = Field(default=15, ge=0)
    approved_supplier_id: Optional[int] = None
    unit_cost: float = Field(default=50.0, ge=0)
    min_order_quantity: int = Field(default=20, ge=1)
    pack_size: int = Field(default=10, ge=1)


class MedicineCreate(MedicineBase):
    pass


class MedicineUpdate(BaseModel):
    generic_name: Optional[str] = None
    brand_name: Optional[str] = None
    category_id: Optional[int] = None
    strength: Optional[str] = None
    dosage_form: Optional[str] = None
    unit_of_measure: Optional[str] = None
    storage_requirement: Optional[str] = None
    criticality: Optional[str] = None
    min_stock_threshold: Optional[int] = Field(None, ge=0)
    default_safety_stock: Optional[int] = Field(None, ge=0)
    approved_supplier_id: Optional[int] = None
    unit_cost: Optional[float] = Field(None, ge=0)
    min_order_quantity: Optional[int] = Field(None, ge=1)
    pack_size: Optional[int] = Field(None, ge=1)
    is_active: Optional[bool] = None


class MedicineOut(MedicineBase):
    id: int
    is_active: bool
    category: Optional[CategoryOut] = None
    approved_supplier: Optional[SupplierOut] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PaginatedMedicines(BaseModel):
    items: List[MedicineOut]
    total: int
    page: int
    page_size: int
