"""Inventory batch, auditable transaction, and historical consumption models."""
from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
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


class InventoryBatch(Base):
    __tablename__ = "inventory_batches"
    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", "batch_number", name="uq_facility_med_batch"),
        Index("ix_batch_fac_med_exp", "facility_id", "medicine_id", "expiry_date"),
    )

    id = Column(Integer, primary_key=True, index=True)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    batch_number = Column(String(64), nullable=False, index=True)
    initial_quantity = Column(Integer, nullable=False)
    current_quantity = Column(Integer, nullable=False)
    reserved_quantity = Column(Integer, nullable=False, default=0)
    received_date = Column(Date, nullable=False)
    manufacturing_date = Column(Date, nullable=False)
    expiry_date = Column(Date, nullable=False, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    storage_condition = Column(String(60), nullable=False, default="room_temp")
    unit_cost = Column(Numeric(10, 2), nullable=False, default=50.00)
    status = Column(String(30), nullable=False, default="active", index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    medicine = relationship("Medicine", back_populates="batches")
    facility = relationship("Facility", back_populates="batches")
    supplier = relationship("Supplier")

    @property
    def usable_available_quantity(self) -> int:
        return max(0, int(self.current_quantity) - int(self.reserved_quantity))


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("inventory_batches.id"), nullable=False, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False, index=True)
    transaction_type = Column(String(40), nullable=False, index=True)
    quantity_delta = Column(Integer, nullable=False)
    reserved_delta = Column(Integer, nullable=False, default=0)
    quantity_before = Column(Integer, nullable=False)
    quantity_after = Column(Integer, nullable=False)
    reference_type = Column(String(40), nullable=True)
    reference_id = Column(Integer, nullable=True)
    notes = Column(Text, nullable=True)
    performed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    batch = relationship("InventoryBatch")
    facility = relationship("Facility")
    medicine = relationship("Medicine")
    performed_by = relationship("User")


class ConsumptionRecord(Base):
    __tablename__ = "consumption_records"
    __table_args__ = (
        Index("ix_consumption_fac_med_date", "facility_id", "medicine_id", "consumption_date"),
    )

    id = Column(Integer, primary_key=True, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False, index=True)
    batch_id = Column(Integer, ForeignKey("inventory_batches.id"), nullable=True)
    consumption_date = Column(Date, nullable=False, index=True)
    quantity_consumed = Column(Integer, nullable=False)
    source = Column(String(40), nullable=False, default="clinical_dispensing")
    recorded_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    facility = relationship("Facility")
    medicine = relationship("Medicine")
    batch = relationship("InventoryBatch")
