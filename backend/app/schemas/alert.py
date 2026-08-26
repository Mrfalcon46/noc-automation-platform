"""
Alert and AlertHistory Pydantic Schemas.
"""

from datetime import datetime

from pydantic import BaseModel, Field


class AlertHistoryResponse(BaseModel):
    id: int
    alert_id: int
    status: str
    message: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AlertBase(BaseModel):
    rule_name: str = Field(..., max_length=255)
    severity: str = Field("critical", max_length=20)
    status: str = Field("active", max_length=20)
    message: str | None = None
    details: dict | None = None
    device_id: int | None = None


class AlertCreate(AlertBase):
    librenms_alert_id: int


class AlertUpdate(BaseModel):
    status: str | None = Field(None, max_length=20)
    message: str | None = None
    acknowledged_by_id: int | None = None
    acknowledged_at: datetime | None = None
    cleared_at: datetime | None = None


class AlertAcknowledgeRequest(BaseModel):
    comment: str | None = None


class AlertResponse(AlertBase):
    id: int
    librenms_alert_id: int
    acknowledged_by_id: int | None = None
    first_triggered_at: datetime
    last_triggered_at: datetime
    acknowledged_at: datetime | None = None
    cleared_at: datetime | None = None
    history: list[AlertHistoryResponse] | None = Field(default_factory=list)

    model_config = {"from_attributes": True}
