"""Pydantic schemas for AI Decision Assistant, notifications, audit logs, and settings."""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class AssistantQueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1000)
    facility_id: Optional[int] = None


class AssistantEvidenceBlock(BaseModel):
    category: str  # historical_facts | current_inventory | forecasts | recommendations | approved_actions
    title: str
    items: List[Dict[str, Any]]


class AssistantQueryResponse(BaseModel):
    query: str
    intent: str
    summary: str
    sections: List[AssistantEvidenceBlock]
    limitations_disclaimer: str
    suggested_followups: List[str]


class NotificationOut(BaseModel):
    id: int
    title: str
    message: str
    severity: str
    category: str
    link: Optional[str] = None
    is_read: bool
    facility_id: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AuditLogOut(BaseModel):
    id: int
    user_id: Optional[int] = None
    username: Optional[str] = None
    user_full_name: Optional[str] = None
    action: str
    entity_type: str
    entity_id: Optional[int] = None
    facility_id: Optional[int] = None
    details_json: str
    created_at: datetime


class SystemSettingOut(BaseModel):
    key: str
    value: str
    value_type: str
    description: Optional[str] = None
    updated_at: datetime

    model_config = {"from_attributes": True}


class SystemSettingUpdate(BaseModel):
    value: str
