"""
Device, DeviceGroup, and Credential Models.

Stores network inventory, SSH/SNMP credentials (encrypted at rest), and device groupings.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import JSON_TYPE, Base

# Many-to-Many association table between devices and device_groups
device_group_members = Table(
    "device_group_members",
    Base.metadata,
    Column("device_id", Integer, ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True),
    Column("group_id", Integer, ForeignKey("device_groups.id", ondelete="CASCADE"), primary_key=True),
)


class Credential(Base):
    """Encrypted credential vault entry for SSH/SNMP switch authentication."""

    __tablename__ = "credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    # Stored as ciphertext encrypted via core/encryption.py
    encrypted_password: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_enable_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    allowed_vendors: Mapped[list[str] | None] = mapped_column(JSON_TYPE, nullable=True)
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
    devices: Mapped[list["Device"]] = relationship("Device", back_populates="credential")

    def __repr__(self) -> str:
        return f"<Credential(id={self.id}, name='{self.name}', user='{self.username}')>"


class DeviceGroup(Base):
    """Logical grouping of devices for bulk configuration management."""

    __tablename__ = "device_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_default_cred_eligible: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    devices: Mapped[list["Device"]] = relationship(
        "Device",
        secondary=device_group_members,
        back_populates="groups",
    )

    def __repr__(self) -> str:
        return f"<DeviceGroup(id={self.id}, name='{self.name}')>"


class Device(Base):
    """Network device (switch, router, firewall) managed by the platform."""

    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    librenms_id: Mapped[int | None] = mapped_column(Integer, unique=True, nullable=True, index=True)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    ip_address: Mapped[str] = mapped_column(String(45), nullable=False, index=True)  # IPv4 or IPv6
    vendor: Mapped[str] = mapped_column(String(50), nullable=False, default="cisco_ios")  # Netmiko device_type
    hardware: Mapped[str | None] = mapped_column(String(100), nullable=True)
    os_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="active", nullable=False)  # active, down, maintenance
    review_state: Mapped[str] = mapped_column(String(30), default="approved", nullable=False, index=True)  # approved, needs_review
    pending_new_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    rejected_sync_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)

    # SSH Host Key Pinning (H2 / N1d) — SHA-256 fingerprint + key type, no TOFU
    ssh_host_key_fingerprint: Mapped[str | None] = mapped_column(Text, nullable=True)
    ssh_host_key_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ssh_host_key_status: Mapped[str] = mapped_column(String(20), default="unverified", nullable=False)  # unverified, pending, approved
    ssh_host_key_pending_fingerprint: Mapped[str | None] = mapped_column(Text, nullable=True)
    ssh_host_key_pending_type: Mapped[str | None] = mapped_column(String(64), nullable=True)

    site_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("sites.id", ondelete="SET NULL"), nullable=True
    )
    credential_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("credentials.id", ondelete="SET NULL"), nullable=True
    )

    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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
    credential: Mapped[Credential | None] = relationship("Credential", back_populates="devices")
    site = relationship("Site", back_populates="devices")
    groups: Mapped[list[DeviceGroup]] = relationship(
        "DeviceGroup",
        secondary=device_group_members,
        back_populates="devices",
    )
    alerts = relationship("Alert", back_populates="device", cascade="all, delete-orphan")
    backups = relationship("ConfigBackup", back_populates="device", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Device(id={self.id}, hostname='{self.hostname}', ip='{self.ip_address}', vendor='{self.vendor}')>"
