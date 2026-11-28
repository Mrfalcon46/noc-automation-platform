"""
Models Package — imports all models for Alembic autogenerate discovery.

When Alembic runs `alembic revision --autogenerate` or `alembic upgrade head`,
it inspects `Base.metadata`. This file explicitly imports every model class so
all tables, foreign keys, and indexes are registered with SQLAlchemy.
"""

from app.core.database import Base
from app.models.alert import Alert, AlertHistory
from app.models.audit import AuditLog
from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult, ConfigTemplate
from app.models.device import Credential, Device, DeviceGroup, device_group_members
from app.models.engineer import AssignmentRule, Engineer, Site
from app.models.setting import AppSetting
from app.models.ticket import Ticket, TicketAssignment, TicketComment
from app.models.user import User, UserRole

__all__ = [
    "Alert",
    "AlertHistory",
    "AppSetting",
    "AssignmentRule",
    "AuditLog",
    "Base",
    "ConfigBackup",
    "ConfigJob",
    "ConfigResult",
    "ConfigTemplate",
    "Credential",
    "Device",
    "DeviceGroup",
    "Engineer",
    "Site",
    "Ticket",
    "TicketAssignment",
    "TicketComment",
    "User",
    "UserRole",
    "device_group_members",
]
