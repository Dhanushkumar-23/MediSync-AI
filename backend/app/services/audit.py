"""Audit logging and notification helper services."""
import json
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session

from app.models.system import AuditLog, Notification, SystemSetting


def log_audit(
    db: Session,
    *,
    user_id: Optional[int],
    action: str,
    entity_type: str,
    entity_id: Optional[int] = None,
    facility_id: Optional[int] = None,
    details: Optional[Dict[str, Any]] = None,
) -> AuditLog:
    entry = AuditLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        facility_id=facility_id,
        details_json=json.dumps(details or {}, default=str),
    )
    db.add(entry)
    return entry


def create_notification(
    db: Session,
    *,
    title: str,
    message: str,
    severity: str = "info",
    category: str = "system",
    facility_id: Optional[int] = None,
    user_id: Optional[int] = None,
    link: Optional[str] = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        facility_id=facility_id,
        title=title,
        message=message,
        severity=severity,
        category=category,
        link=link,
    )
    db.add(notif)
    return notif


def get_setting_int(db: Session, key: str, default: int) -> int:
    setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if not setting:
        return default
    try:
        return int(float(setting.value))
    except ValueError:
        return default


def get_setting_float(db: Session, key: str, default: float) -> float:
    setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if not setting:
        return default
    try:
        return float(setting.value)
    except ValueError:
        return default
