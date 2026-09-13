"""
Ticket, TicketComment, and TicketAssignment Pydantic Schemas.
"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.engineer import EngineerResponse


# ── Author Brief Schema ──────────────────────────────────────────
class UserBriefResponse(BaseModel):
    id: int
    email: str
    full_name: str | None = None
    role: str

    model_config = {"from_attributes": True}


# ── TicketComment Schemas ────────────────────────────────────────
class TicketCommentBase(BaseModel):
    comment: str
    is_internal: bool = False


class TicketCommentCreate(TicketCommentBase):
    pass


class TicketCommentResponse(TicketCommentBase):
    id: int
    ticket_id: int
    author_id: int | None = None
    created_at: datetime
    author: UserBriefResponse | None = None

    model_config = {"from_attributes": True}


# ── TicketAssignment Schemas ─────────────────────────────────────
class TicketAssignmentCreate(BaseModel):
    engineer_id: int | None = None
    assignment_reason: str | None = Field(None, max_length=255)


class TicketAssignmentResponse(BaseModel):
    id: int
    ticket_id: int
    engineer_id: int
    assigned_by_id: int | None = None
    assignment_reason: str | None = None
    assigned_at: datetime
    engineer: EngineerResponse | None = None

    model_config = {"from_attributes": True}


# ── Ticket Schemas ───────────────────────────────────────────────
class TicketBase(BaseModel):
    title: str = Field(..., max_length=255)
    description: str | None = None
    priority: str = Field("P2", max_length=10)
    status: str = Field("open", max_length=20)
    device_id: int | None = None
    alert_id: int | None = None


class TicketCreate(TicketBase):
    engineer_id: int | None = None  # Optional initial assignee


class TicketUpdate(BaseModel):
    title: str | None = Field(None, max_length=255)
    description: str | None = None
    priority: str | None = Field(None, max_length=10)
    status: str | None = Field(None, max_length=20)
    notification_status: str | None = Field(None, max_length=20)
    resolved_at: datetime | None = None
    closed_at: datetime | None = None


class TicketResponse(TicketBase):
    id: int
    ticket_number: str
    notification_status: str
    created_by_id: int | None = None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    comments: list[TicketCommentResponse] | None = Field(default_factory=list)
    assignments: list[TicketAssignmentResponse] | None = Field(default_factory=list)

    model_config = {"from_attributes": True}
