"""
AppSetting Pydantic Schemas.
"""

from datetime import datetime

from pydantic import BaseModel, Field


class AppSettingBase(BaseModel):
    key: str = Field(..., max_length=100)
    value: str | None = None
    description: str | None = Field(None, max_length=255)
    is_secret: bool = False


class AppSettingCreate(AppSettingBase):
    pass


class AppSettingUpdate(BaseModel):
    value: str | None = None
    description: str | None = Field(None, max_length=255)
    is_secret: bool | None = None


class AppSettingResponse(AppSettingBase):
    id: int
    updated_at: datetime
    updated_by_id: int | None = None

    model_config = {"from_attributes": True}
