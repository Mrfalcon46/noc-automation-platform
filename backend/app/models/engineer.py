"""
Engineer, Site, and AssignmentRule Models.

Handles engineer roster, on-call schedules, site mappings, and automated
multi-criteria ticket assignment rules.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Site(Base):
    """Physical or logical network site / datacenter."""

    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    devices = relationship("Device", back_populates="site")
    engineers: Mapped[list["Engineer"]] = relationship("Engineer", back_populates="site")
    assignment_rules: Mapped[list["AssignmentRule"]] = relationship("AssignmentRule", back_populates="site")

    def __repr__(self) -> str:
        return f"<Site(id={self.id}, code='{self.code}', name='{self.name}')>"


class Engineer(Base):
    """NOC or field engineer for alert dispatch and ticket resolution."""

    __tablename__ = "engineers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)  # E.164 WhatsApp format (+1234567890)
    tier: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1 = L1, 2 = L2, 3 = L3 NOC
    skills: Mapped[str | None] = mapped_column(String(255), nullable=True)  # Comma-separated or tags
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_on_call: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    site_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sites.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    site: Mapped[Site | None] = relationship("Site", back_populates="engineers")
    ticket_assignments = relationship("TicketAssignment", back_populates="engineer", cascade="all, delete-orphan", passive_deletes=True)
    assigned_rules = relationship("AssignmentRule", back_populates="target_engineer", passive_deletes=True)

    def __repr__(self) -> str:
        return f"<Engineer(id={self.id}, name='{self.name}', tier={self.tier}, on_call={self.is_on_call})>"


class AssignmentRule(Base):
    """
    Automated ticket assignment rule.
    Evaluated in priority order to match incoming alerts with the most qualified engineer.
    """

    __tablename__ = "assignment_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)  # Lower = higher precedence
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Match criteria (nullable = wildcard match)
    match_severity: Mapped[str | None] = mapped_column(String(20), nullable=True)  # critical, warning
    match_vendor: Mapped[str | None] = mapped_column(String(50), nullable=True)
    match_rule_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    match_site_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sites.id", ondelete="CASCADE"), nullable=True
    )

    # Target assignment action
    target_engineer_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("engineers.id", ondelete="SET NULL"), nullable=True
    )
    target_tier: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    site: Mapped[Site | None] = relationship("Site", back_populates="assignment_rules")
    target_engineer: Mapped[Engineer | None] = relationship("Engineer", back_populates="assigned_rules")

    def __repr__(self) -> str:
        return f"<AssignmentRule(id={self.id}, name='{self.name}', priority={self.priority})>"
