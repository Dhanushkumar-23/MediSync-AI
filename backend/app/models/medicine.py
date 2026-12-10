"""Medicine catalogue, categories, and suppliers models."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class MedicineCategory(Base):
    __tablename__ = "medicine_categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    medicines = relationship("Medicine", back_populates="category")


class Supplier(Base):
    __tablename__ = "suppliers"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(160), nullable=False, index=True)
    contact_person = Column(String(120), nullable=False)
    email = Column(String(150), nullable=False)
    phone = Column(String(40), nullable=False)
    address = Column(String(255), nullable=False)
    city = Column(String(100), nullable=False)
    default_lead_time_days = Column(Integer, nullable=False, default=7)
    reliability_score = Column(Numeric(4, 2), nullable=False, default=0.95)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class Medicine(Base):
    __tablename__ = "medicines"
    __table_args__ = (
        UniqueConstraint(
            "generic_name",
            "strength",
            "dosage_form",
            "unit_of_measure",
            name="uq_medicine_specification",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    generic_code = Column(String(40), unique=True, nullable=False, index=True)
    generic_name = Column(String(160), nullable=False, index=True)
    brand_name = Column(String(160), nullable=False)
    category_id = Column(Integer, ForeignKey("medicine_categories.id"), nullable=False, index=True)
    strength = Column(String(60), nullable=False)
    dosage_form = Column(String(60), nullable=False)
    unit_of_measure = Column(String(40), nullable=False)
    storage_requirement = Column(String(60), nullable=False, default="room_temp")
    criticality = Column(String(30), nullable=False, default="essential", index=True)
    min_stock_threshold = Column(Integer, nullable=False, default=20)
    default_safety_stock = Column(Integer, nullable=False, default=15)
    approved_supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True, index=True)
    unit_cost = Column(Numeric(10, 2), nullable=False, default=50.00)
    min_order_quantity = Column(Integer, nullable=False, default=20)
    pack_size = Column(Integer, nullable=False, default=10)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    category = relationship("MedicineCategory", back_populates="medicines")
    approved_supplier = relationship("Supplier")
    batches = relationship("InventoryBatch", back_populates="medicine")
