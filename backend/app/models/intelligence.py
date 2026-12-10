"""AI intelligence models: Forecast, StockoutPrediction, ExpiryRisk, RedistributionRecommendation."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Forecast(Base):
    __tablename__ = "forecasts"

    id = Column(Integer, primary_key=True, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False, index=True)
    method = Column(String(40), nullable=False)
    avg_daily_demand = Column(Float, nullable=False)
    demand_std_dev = Column(Float, nullable=False, default=0.0)
    forecast_7d = Column(Float, nullable=False)
    forecast_15d = Column(Float, nullable=False)
    forecast_30d = Column(Float, nullable=False)
    mae = Column(Float, nullable=True)
    rmse = Column(Float, nullable=True)
    confidence_note = Column(String(255), nullable=False)
    observation_count = Column(Integer, nullable=False, default=0)
    is_insufficient_data = Column(Boolean, default=False, nullable=False)
    daily_series_json = Column(Text, nullable=False, default="[]")
    generated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    facility = relationship("Facility")
    medicine = relationship("Medicine")


class StockoutPrediction(Base):
    __tablename__ = "stockout_predictions"

    id = Column(Integer, primary_key=True, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False, index=True)
    forecast_id = Column(Integer, ForeignKey("forecasts.id"), nullable=True)
    current_usable_stock = Column(Integer, nullable=False)
    reserved_stock = Column(Integer, nullable=False, default=0)
    incoming_stock = Column(Integer, nullable=False, default=0)
    avg_daily_consumption = Column(Float, nullable=False)
    forecast_demand_7d = Column(Float, nullable=False)
    forecast_demand_15d = Column(Float, nullable=False)
    forecast_demand_30d = Column(Float, nullable=False)
    estimated_days_remaining = Column(Float, nullable=True)
    predicted_stockout_date = Column(Date, nullable=True)
    risk_level = Column(String(20), nullable=False, index=True)
    forecast_method = Column(String(40), nullable=False)
    uncertainty_note = Column(String(255), nullable=False)
    observation_count = Column(Integer, nullable=False, default=0)
    is_insufficient_data = Column(Boolean, default=False, nullable=False)
    recommended_action = Column(Text, nullable=False)
    generated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    facility = relationship("Facility")
    medicine = relationship("Medicine")
    forecast = relationship("Forecast")


class ExpiryRisk(Base):
    __tablename__ = "expiry_risks"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("inventory_batches.id"), nullable=False, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False, index=True)
    days_until_expiry = Column(Integer, nullable=False)
    expiry_bucket = Column(String(30), nullable=False, index=True)
    current_usable_quantity = Column(Integer, nullable=False)
    expected_consumed_before_expiry = Column(Float, nullable=False)
    quantity_at_risk = Column(Integer, nullable=False)
    potential_wastage_value = Column(Numeric(12, 2), nullable=False)
    is_transfer_eligible = Column(Boolean, default=True, nullable=False)
    ineligibility_reason = Column(String(255), nullable=True)
    recommended_action = Column(Text, nullable=False)
    generated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    batch = relationship("InventoryBatch")
    facility = relationship("Facility")
    medicine = relationship("Medicine")


class RedistributionRecommendation(Base):
    __tablename__ = "redistribution_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    source_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    destination_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False, index=True)
    batch_id = Column(Integer, ForeignKey("inventory_batches.id"), nullable=False, index=True)
    donor_available_quantity = Column(Integer, nullable=False)
    recommended_quantity = Column(Integer, nullable=False)
    destination_stock_before = Column(Integer, nullable=False)
    destination_days_before = Column(Float, nullable=True)
    destination_days_after = Column(Float, nullable=True)
    expected_destination_shortage_date = Column(Date, nullable=True)
    distance_km = Column(Float, nullable=False)
    estimated_travel_hours = Column(Float, nullable=False)
    estimated_transport_cost = Column(Numeric(10, 2), nullable=False)
    batch_expiry_date = Column(Date, nullable=False)
    expiry_risk_units_saved = Column(Integer, nullable=False, default=0)
    priority_score = Column(Float, nullable=False, index=True)
    risk_reduction_pct = Column(Float, nullable=False, default=0.0)
    status = Column(String(30), nullable=False, default="recommended", index=True)
    explanation = Column(Text, nullable=False)
    scoring_breakdown_json = Column(Text, nullable=False, default="{}")
    generated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    source_facility = relationship("Facility", foreign_keys=[source_facility_id])
    destination_facility = relationship("Facility", foreign_keys=[destination_facility_id])
    medicine = relationship("Medicine")
    batch = relationship("InventoryBatch")
