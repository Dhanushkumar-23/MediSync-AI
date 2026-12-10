"""Facility and inter-facility transportation models."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Facility(Base):
    __tablename__ = "facilities"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(180), nullable=False, index=True)
    facility_type = Column(String(80), nullable=False, index=True)
    address = Column(String(255), nullable=False)
    city = Column(String(100), nullable=False, index=True)
    state = Column(String(100), nullable=False, default="Maharashtra")
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    contact_person = Column(String(120), nullable=False)
    contact_phone = Column(String(40), nullable=False)
    contact_email = Column(String(150), nullable=False)
    storage_capacity = Column(Integer, nullable=False, default=10000)
    cold_storage_capacity = Column(Integer, nullable=False, default=2000)
    operating_status = Column(String(30), nullable=False, default="active", index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    assigned_users = relationship("User", back_populates="assigned_facility", foreign_keys="User.assigned_facility_id")
    batches = relationship("InventoryBatch", back_populates="facility")


class FacilityTransportDetail(Base):
    __tablename__ = "facility_transport_details"
    __table_args__ = (
        UniqueConstraint("from_facility_id", "to_facility_id", name="uq_transport_route"),
    )

    id = Column(Integer, primary_key=True, index=True)
    from_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    to_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    distance_km = Column(Float, nullable=False)
    estimated_travel_hours = Column(Float, nullable=False)
    transport_cost_per_unit = Column(Numeric(10, 2), nullable=False, default=2.50)
    fixed_dispatch_cost = Column(Numeric(10, 2), nullable=False, default=450.00)
    cold_chain_supported = Column(Boolean, default=True, nullable=False)
    max_travel_hours_allowed = Column(Float, nullable=False, default=24.0)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    from_facility = relationship("Facility", foreign_keys=[from_facility_id])
    to_facility = relationship("Facility", foreign_keys=[to_facility_id])
