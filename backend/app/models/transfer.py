"""Transfer workflow models: TransferRequest, TransferItem, TransferStatusHistory."""
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class TransferRequest(Base):
    __tablename__ = "transfer_requests"

    id = Column(Integer, primary_key=True, index=True)
    transfer_code = Column(String(40), unique=True, nullable=False, index=True)
    recommendation_id = Column(Integer, ForeignKey("redistribution_recommendations.id"), nullable=True, index=True)
    source_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    destination_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False, index=True)
    status = Column(String(30), nullable=False, default="pending_approval", index=True)
    priority = Column(String(20), nullable=False, default="high")
    distance_km = Column(Float, nullable=True)
    estimated_travel_hours = Column(Float, nullable=True)
    estimated_transport_cost = Column(Numeric(10, 2), nullable=True)
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    rejection_reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    expected_arrival_at = Column(DateTime(timezone=True), nullable=True)
    dispatched_at = Column(DateTime(timezone=True), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    recommendation = relationship("RedistributionRecommendation")
    source_facility = relationship("Facility", foreign_keys=[source_facility_id])
    destination_facility = relationship("Facility", foreign_keys=[destination_facility_id])
    requested_by = relationship("User", foreign_keys=[requested_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])
    items = relationship("TransferItem", back_populates="transfer_request", cascade="all, delete-orphan")
    status_history = relationship(
        "TransferStatusHistory",
        back_populates="transfer_request",
        cascade="all, delete-orphan",
        order_by="TransferStatusHistory.created_at.asc()",
    )


class TransferItem(Base):
    __tablename__ = "transfer_items"

    id = Column(Integer, primary_key=True, index=True)
    transfer_request_id = Column(Integer, ForeignKey("transfer_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False, index=True)
    batch_id = Column(Integer, ForeignKey("inventory_batches.id"), nullable=False, index=True)
    requested_quantity = Column(Integer, nullable=False)
    approved_quantity = Column(Integer, nullable=True)
    dispatched_quantity = Column(Integer, nullable=True)
    received_quantity = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    transfer_request = relationship("TransferRequest", back_populates="items")
    medicine = relationship("Medicine")
    batch = relationship("InventoryBatch")


class TransferStatusHistory(Base):
    __tablename__ = "transfer_status_history"

    id = Column(Integer, primary_key=True, index=True)
    transfer_request_id = Column(Integer, ForeignKey("transfer_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    from_status = Column(String(30), nullable=True)
    to_status = Column(String(30), nullable=False)
    changed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    transfer_request = relationship("TransferRequest", back_populates="status_history")
    changed_by = relationship("User")
