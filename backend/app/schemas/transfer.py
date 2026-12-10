"""Pydantic schemas for transfer workflow and procurement recommendations/POs."""
from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class TransferItemInput(BaseModel):
    medicine_id: int
    batch_id: int
    requested_quantity: int = Field(..., gt=0)


class TransferCreateRequest(BaseModel):
    recommendation_id: Optional[int] = None
    source_facility_id: int
    destination_facility_id: int
    priority: str = Field(default="high")
    notes: Optional[str] = None
    items: List[TransferItemInput] = Field(..., min_length=1)


class TransferApproveItem(BaseModel):
    item_id: int
    approved_quantity: int = Field(..., gt=0)


class TransferApproveRequest(BaseModel):
    items: Optional[List[TransferApproveItem]] = None
    comment: Optional[str] = None


class TransferRejectRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class TransferActionRequest(BaseModel):
    comment: Optional[str] = None


class TransferItemOut(BaseModel):
    id: int
    medicine_id: int
    medicine_name: str
    generic_code: str
    batch_id: int
    batch_number: str
    expiry_date: date
    requested_quantity: int
    approved_quantity: Optional[int] = None
    dispatched_quantity: Optional[int] = None
    received_quantity: Optional[int] = None


class TransferHistoryOut(BaseModel):
    id: int
    from_status: Optional[str] = None
    to_status: str
    changed_by_name: Optional[str] = None
    comment: Optional[str] = None
    created_at: datetime


class TransferOut(BaseModel):
    id: int
    transfer_code: str
    recommendation_id: Optional[int] = None
    source_facility_id: int
    source_facility_name: str
    source_facility_code: str
    destination_facility_id: int
    destination_facility_name: str
    destination_facility_code: str
    status: str
    priority: str
    distance_km: Optional[float] = None
    estimated_travel_hours: Optional[float] = None
    estimated_transport_cost: Optional[float] = None
    requested_by_name: Optional[str] = None
    approved_by_name: Optional[str] = None
    rejection_reason: Optional[str] = None
    notes: Optional[str] = None
    expected_arrival_at: Optional[datetime] = None
    dispatched_at: Optional[datetime] = None
    received_at: Optional[datetime] = None
    created_at: datetime
    items: List[TransferItemOut] = []
    status_history: List[TransferHistoryOut] = []


class ProcurementRecommendationOut(BaseModel):
    facility_id: int
    facility_name: str
    facility_code: str
    medicine_id: int
    medicine_name: str
    generic_code: str
    criticality: str
    current_usable_stock: int
    reserved_stock: int
    incoming_po_stock: int
    incoming_transfer_stock: int
    covered_by_redistribution: int
    avg_daily_demand: float
    forecast_demand_30d: float
    safety_stock: int
    lead_time_days: int
    reorder_point: int
    suggested_order_quantity: int
    min_order_quantity: int
    pack_size: int
    supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    estimated_cost: float
    expected_delivery_date: date
    priority: str
    reason: str


class PurchaseOrderCreateItem(BaseModel):
    medicine_id: int
    ordered_quantity: int = Field(..., gt=0)
    suggested_quantity: int = Field(..., ge=0)
    reorder_point: int = Field(default=0, ge=0)
    reason: Optional[str] = None


class PurchaseOrderCreateRequest(BaseModel):
    facility_id: int
    supplier_id: int
    priority: str = Field(default="high")
    reason: Optional[str] = None
    items: List[PurchaseOrderCreateItem] = Field(..., min_length=1)


class PurchaseOrderItemOut(BaseModel):
    id: int
    medicine_id: int
    medicine_name: str
    suggested_quantity: int
    ordered_quantity: int
    received_quantity: int
    unit_cost: float
    line_total: float
    reorder_point: int
    reason: Optional[str] = None


class PurchaseOrderOut(BaseModel):
    id: int
    po_number: str
    facility_id: int
    facility_name: str
    supplier_id: int
    supplier_name: str
    status: str
    priority: str
    total_estimated_cost: float
    expected_delivery_date: Optional[date] = None
    reason: Optional[str] = None
    created_at: datetime
    items: List[PurchaseOrderItemOut] = []
