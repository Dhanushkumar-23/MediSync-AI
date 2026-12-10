"""Pydantic schemas for inventory batches, transactions, and stock movements."""
from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class BatchOut(BaseModel):
    id: int
    medicine_id: int
    facility_id: int
    batch_number: str
    initial_quantity: int
    current_quantity: int
    reserved_quantity: int
    usable_available_quantity: int
    received_date: date
    manufacturing_date: date
    expiry_date: date
    supplier_id: Optional[int] = None
    storage_condition: str
    unit_cost: float
    status: str
    medicine_name: Optional[str] = None
    medicine_generic_code: Optional[str] = None
    medicine_strength: Optional[str] = None
    medicine_dosage_form: Optional[str] = None
    medicine_criticality: Optional[str] = None
    facility_name: Optional[str] = None
    facility_code: Optional[str] = None
    supplier_name: Optional[str] = None
    days_until_expiry: Optional[int] = None

    model_config = {"from_attributes": True}


class StockReceiveRequest(BaseModel):
    facility_id: int
    medicine_id: int
    batch_number: str = Field(..., min_length=2, max_length=64)
    quantity: int = Field(..., gt=0)
    received_date: Optional[date] = None
    manufacturing_date: date
    expiry_date: date
    supplier_id: Optional[int] = None
    storage_condition: str = Field(default="room_temp")
    unit_cost: Optional[float] = Field(None, ge=0)
    notes: Optional[str] = None


class StockConsumeRequest(BaseModel):
    facility_id: int
    medicine_id: int
    quantity: int = Field(..., gt=0)
    batch_id: Optional[int] = None
    consumption_date: Optional[date] = None
    notes: Optional[str] = None


class StockAdjustRequest(BaseModel):
    batch_id: int
    quantity_delta: int
    reason: str = Field(..., min_length=3, max_length=255)

    @field_validator("quantity_delta")
    @classmethod
    def check_non_zero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("quantity_delta cannot be zero")
        return v


class StockReserveRequest(BaseModel):
    batch_id: int
    quantity: int = Field(..., gt=0)
    action: str = Field(..., pattern="^(reserve|release)$")
    notes: Optional[str] = None


class InventoryTransactionOut(BaseModel):
    id: int
    batch_id: int
    facility_id: int
    medicine_id: int
    transaction_type: str
    quantity_delta: int
    reserved_delta: int
    quantity_before: int
    quantity_after: int
    reference_type: Optional[str] = None
    reference_id: Optional[int] = None
    notes: Optional[str] = None
    performed_by_name: Optional[str] = None
    batch_number: Optional[str] = None
    facility_name: Optional[str] = None
    medicine_name: Optional[str] = None
    created_at: datetime


class PaginatedBatches(BaseModel):
    items: List[BatchOut]
    total: int
    page: int
    page_size: int
