"""Export all 22 ORM models so Alembic and SQLAlchemy metadata register every table."""
from app.models.auth import Role, User
from app.models.facility import Facility, FacilityTransportDetail
from app.models.medicine import MedicineCategory, Medicine, Supplier
from app.models.inventory import InventoryBatch, InventoryTransaction, ConsumptionRecord
from app.models.procurement import PurchaseOrder, PurchaseOrderItem
from app.models.intelligence import (
    Forecast,
    StockoutPrediction,
    ExpiryRisk,
    RedistributionRecommendation,
)
from app.models.transfer import TransferRequest, TransferItem, TransferStatusHistory
from app.models.system import Notification, AuditLog, SystemSetting

__all__ = [
    "Role",
    "User",
    "Facility",
    "FacilityTransportDetail",
    "MedicineCategory",
    "Medicine",
    "Supplier",
    "InventoryBatch",
    "InventoryTransaction",
    "ConsumptionRecord",
    "PurchaseOrder",
    "PurchaseOrderItem",
    "Forecast",
    "StockoutPrediction",
    "ExpiryRisk",
    "RedistributionRecommendation",
    "TransferRequest",
    "TransferItem",
    "TransferStatusHistory",
    "Notification",
    "AuditLog",
    "SystemSetting",
]
