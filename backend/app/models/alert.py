"""
Alert and AlertHistory Models — Contracts C4 & C10.

Stores polled alerts from LibreNMS with a UNIQUE constraint on `librenms_alert_id`
to guarantee idempotent polling and prevent duplicate tickets/pages.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import JSON_TYPE, Base


class Alert(Base):
    """
    Network alert ingested from LibreNMS.
    librenms_alert_id has a UNIQUE constraint to guarantee idempotency.
    """

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    librenms_alert_id: Mapped[int] = mapped_column(
        Integer, unique=True, nullable=False, index=True
    )
    rule_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(
        String(20), nullable=False, default="critical", index=True
    )  # critical, warning, ok
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", index=True
    )  # active, acknowledged, cleared

    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON_TYPE, nullable=True)

    device_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=True, index=True
    )
    acknowledged_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    first_triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    last_triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    device = relationship("Device", back_populates="alerts")
    acknowledged_by = relationship("User", foreign_keys=[acknowledged_by_id])
    ticket = relationship("Ticket", back_populates="alert", uselist=False)
    history: Mapped[list["AlertHistory"]] = relationship(
        "AlertHistory", back_populates="alert", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Alert(id={self.id}, librenms_id={self.librenms_alert_id}, rule='{self.rule_name}', severity='{self.severity}')>"


class AlertHistory(Base):
    """Audit log of status changes and polling events for an alert."""

    __tablename__ = "alert_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    alert: Mapped[Alert] = relationship("Alert", back_populates="history")

    def __repr__(self) -> str:
        return f"<AlertHistory(id={self.id}, alert_id={self.alert_id}, status='{self.status}')>"
