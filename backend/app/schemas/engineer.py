"""
Site, Engineer, and AssignmentRule Pydantic Schemas.
"""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


# ── Site Schemas ─────────────────────────────────────────────────
class SiteBase(BaseModel):
    name: str = Field(..., max_length=100)
    code: str = Field(..., max_length=20)
    address: str | None = Field(None, max_length=255)


class SiteCreate(SiteBase):
    pass


class SiteUpdate(BaseModel):
    name: str | None = Field(None, max_length=100)
    code: str | None = Field(None, max_length=20)
    address: str | None = Field(None, max_length=255)


class SiteResponse(SiteBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Engineer Schemas ─────────────────────────────────────────────
class EngineerBase(BaseModel):
    name: str = Field(..., max_length=100)
    email: str = Field(..., max_length=255)
    phone: str = Field(..., max_length=30)
    tier: int = Field(1, ge=1, le=3)
    skills: str | None = Field(None, max_length=255)
    is_active: bool = True
    is_on_call: bool = False
    site_id: int | None = None


class EngineerCreate(EngineerBase):
    role: str = Field("engineer", description="System user role: admin, engineer, or viewer")
    password: str | None = Field(None, description="Custom login password (auto-generated if omitted)")


class EngineerUpdate(BaseModel):
    name: str | None = Field(None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=30)
    tier: int | None = Field(None, ge=1, le=3)
    skills: str | None = Field(None, max_length=255)
    is_active: bool | None = None
    is_on_call: bool | None = None
    site_id: int | None = None


class EngineerResponse(EngineerBase):
    id: int
    created_at: datetime
    updated_at: datetime
    role: str | None = "engineer"
    generated_password: str | None = None
    active_tickets_count: int = 0

    model_config = {"from_attributes": True}


# ── AssignmentRule Schemas ───────────────────────────────────────
class AssignmentRuleBase(BaseModel):
    name: str = Field(..., max_length=100)
    priority: int = Field(100, ge=1)
    is_active: bool = True
    match_severity: str | None = Field(None, max_length=20)
    match_vendor: str | None = Field(None, max_length=50)
    match_rule_name: str | None = Field(None, max_length=100)
    match_site_id: int | None = None
    target_engineer_id: int | None = None
    target_tier: int | None = Field(None, ge=1, le=3)


class AssignmentRuleCreate(AssignmentRuleBase):
    pass


class AssignmentRuleUpdate(BaseModel):
    name: str | None = Field(None, max_length=100)
    priority: int | None = Field(None, ge=1)
    is_active: bool | None = None
    match_severity: str | None = Field(None, max_length=20)
    match_vendor: str | None = Field(None, max_length=50)
    match_rule_name: str | None = Field(None, max_length=100)
    match_site_id: int | None = None
    target_engineer_id: int | None = None
    target_tier: int | None = Field(None, ge=1, le=3)


class AssignmentRuleResponse(AssignmentRuleBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}
