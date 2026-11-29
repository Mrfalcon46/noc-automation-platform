"""
ConfigJob, ConfigTemplate, ConfigBackup, and ConfigResult Models — Contracts C6 & C10.

Manages Jinja2 configuration templates, multi-vendor push jobs, per-device results,
and switch configuration backups stored directly in PostgreSQL (Contract C10).
"""

from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import JSON_TYPE, Base


class ConfigTemplate(Base):
    """Jinja2 configuration template for network device automation."""

    __tablename__ = "config_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vendor: Mapped[str] = mapped_column(String(50), nullable=False, default="cisco_ios")
    content: Mapped[str] = mapped_column(Text, nullable=False)  # Jinja2 template body
    variables_schema: Mapped[dict | None] = mapped_column(JSON_TYPE, nullable=True)

    created_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    credential_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("credentials.id", ondelete="SET NULL"), nullable=True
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
    created_by = relationship("User", foreign_keys=[created_by_id])
    jobs = relationship("ConfigJob", back_populates="template")

    def __repr__(self) -> str:
        return f"<ConfigTemplate(id={self.id}, name='{self.name}', vendor='{self.vendor}')>"


class ConfigBackup(Base):
    """
    Switch running-configuration snapshot — Contract C10.
    Stored exclusively in PostgreSQL `config_text` to guarantee transactional
    consistency, SQL diffing, and zero file-system volume sync bugs across workers.
    """

    __tablename__ = "config_backups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    config_text: Mapped[str] = mapped_column(Text, nullable=False)
    raw_config_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    backup_type: Mapped[str] = mapped_column(
        String(20), default="pre_change", nullable=False
    )  # pre_change, periodic, manual
    job_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("config_jobs.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    # Relationships
    device = relationship("Device", back_populates="backups")
    job = relationship("ConfigJob", foreign_keys=[job_id])

    def __repr__(self) -> str:
        return f"<ConfigBackup(id={self.id}, device_id={self.device_id}, type='{self.backup_type}')>"


class ConfigJob(Base):
    """Asynchronous batch or single-device configuration push job."""

    __tablename__ = "config_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(36), unique=True, nullable=False, index=True
    )  # UUID4
    template_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("config_templates.id", ondelete="SET NULL"), nullable=True
    )
    raw_commands: Mapped[str | None] = mapped_column(Text, nullable=True)
    variables: Mapped[dict | None] = mapped_column(JSON_TYPE, nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False, index=True
    )  # pending, running, completed, failed, partially_failed
    total_devices: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_by_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    credential_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("credentials.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    template = relationship("ConfigTemplate", back_populates="jobs")
    created_by = relationship("User", foreign_keys=[created_by_id])
    results: Mapped[list["ConfigResult"]] = relationship(
        "ConfigResult", back_populates="job", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<ConfigJob(id={self.id}, job_id='{self.job_id}', status='{self.status}')>"


class ConfigResult(Base):
    """Execution result and output log for an individual device within a ConfigJob."""

    __tablename__ = "config_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("config_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False
    )  # pending, running, success, failed, skipped
    rendered_config: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    backup_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("config_backups.id", ondelete="SET NULL"), nullable=True
    )

    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    job: Mapped[ConfigJob] = relationship("ConfigJob", back_populates="results")
    device = relationship("Device")
    backup = relationship("ConfigBackup", foreign_keys=[backup_id])

    def __repr__(self) -> str:
        return f"<ConfigResult(job_id={self.job_id}, device_id={self.device_id}, status='{self.status}')>"
