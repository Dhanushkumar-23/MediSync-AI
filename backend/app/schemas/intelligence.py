"""Pydantic schemas for forecasts, stockout predictions, expiry risks, and redistribution."""
from datetime import date, datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DailyForecastPoint(BaseModel):
    date: str
    historical: Optional[float] = None
    predicted: Optional[float] = None


class StockoutPredictionOut(BaseModel):
    id: int
    facility_id: int
    facility_name: str
    facility_code: str
    medicine_id: int
    medicine_name: str
    generic_code: str
    criticality: str
    current_usable_stock: int
    reserved_stock: int
    incoming_stock: int
    avg_daily_consumption: float
    forecast_demand_7d: float
    forecast_demand_15d: float
    forecast_demand_30d: float
    estimated_days_remaining: Optional[float] = None
    predicted_stockout_date: Optional[date] = None
    risk_level: str
    forecast_method: str
    uncertainty_note: str
    observation_count: int
    is_insufficient_data: bool
    recommended_action: str
    mae: Optional[float] = None
    rmse: Optional[float] = None
    daily_series: List[DailyForecastPoint] = []
    generated_at: datetime


class PredictionRunRequest(BaseModel):
    facility_id: Optional[int] = None
    medicine_id: Optional[int] = None
    method: str = Field(default="auto", pattern="^(auto|sma|wma|exponential_smoothing|ml_regression)$")


class ExpiryRiskOut(BaseModel):
    id: int
    batch_id: int
    batch_number: str
    facility_id: int
    facility_name: str
    facility_code: str
    medicine_id: int
    medicine_name: str
    generic_code: str
    expiry_date: date
    days_until_expiry: int
    expiry_bucket: str
    current_usable_quantity: int
    expected_consumed_before_expiry: float
    quantity_at_risk: int
    potential_wastage_value: float
    is_transfer_eligible: bool
    ineligibility_reason: Optional[str] = None
    recommended_action: str
    generated_at: datetime


class RedistributionRecommendationOut(BaseModel):
    id: int
    source_facility_id: int
    source_facility_name: str
    source_facility_code: str
    destination_facility_id: int
    destination_facility_name: str
    destination_facility_code: str
    medicine_id: int
    medicine_name: str
    generic_code: str
    strength: str
    dosage_form: str
    criticality: str
    batch_id: int
    batch_number: str
    donor_available_quantity: int
    recommended_quantity: int
    destination_stock_before: int
    destination_days_before: Optional[float] = None
    destination_days_after: Optional[float] = None
    expected_destination_shortage_date: Optional[date] = None
    distance_km: float
    estimated_travel_hours: float
    estimated_transport_cost: float
    batch_expiry_date: date
    expiry_risk_units_saved: int
    priority_score: float
    risk_reduction_pct: float
    status: str
    explanation: str
    scoring_breakdown: Dict[str, Any] = {}
    generated_at: datetime
