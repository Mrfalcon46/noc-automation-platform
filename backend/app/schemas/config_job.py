"""
ConfigTemplate, ConfigBackup, ConfigJob, and ConfigResult Pydantic Schemas.
"""

import ipaddress
import re
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Conservative ASCII allowlists (using \Z to reject trailing newlines)
_IDENT_RE = re.compile(r"^[A-Za-z0-9_.\-/:]+\Z")
_HOST_RE = re.compile(r"^[A-Za-z0-9_.\-]+\Z")
_SAFE_TEXT_RE = re.compile(r"^[A-Za-z0-9 _.\-,:/()]+\Z")


def _validate_safe_text(val: str, field_name: str, allow_empty: bool = False) -> str:
    if val == "" and allow_empty:
        return val
    if not _SAFE_TEXT_RE.fullmatch(val):
        raise ValueError(
            f"{field_name} may only contain ASCII letters, digits, spaces, and _ - . , : / ( )"
        )
    return val


def _validate_ip_or_host(val: str, field_name: str) -> str:
    v = val.strip()
    try:
        ipaddress.ip_address(v)
        return v
    except ValueError:
        if not _HOST_RE.fullmatch(v) or len(v) > 253:
            raise ValueError(f"{field_name} must be a valid IP address or hostname")
        return v


def _validate_acl_addr(val: str, field_name: str) -> str:
    v = val.strip()
    if v.lower() == "any":
        return "any"
    try:
        if "/" in v:
            ipaddress.IPv4Network(v, strict=False)
        else:
            ipaddress.IPv4Address(v)
        return v
    except ValueError as exc:
        raise ValueError(f"{field_name} must be 'any', an IPv4 address, or IPv4/prefix") from exc


class AdminStateEnum(str, Enum):
    SHUTDOWN = "shutdown"
    NO_SHUTDOWN = "no shutdown"


class PortModeEnum(str, Enum):
    ACCESS = "access"
    TRUNK = "trunk"


class SpeedEnum(str, Enum):
    AUTO = "auto"
    S10 = "10"
    S100 = "100"
    S1000 = "1000"
    S10000 = "10000"


class AclActionEnum(str, Enum):
    PERMIT = "permit"
    DENY = "deny"
    DISCARD = "discard"
    ACCEPT = "accept"
    REJECT = "reject"


class AclProtocolEnum(str, Enum):
    IP = "ip"
    TCP = "tcp"
    UDP = "udp"
    ICMP = "icmp"


class GuidedVlanParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vlan_id: int = Field(..., ge=1, le=4094)
    name: str = Field(..., min_length=1, max_length=64)
    port: str | None = Field(None, max_length=64)
    mode: PortModeEnum = PortModeEnum.ACCESS
    allowed_vlans: str | None = Field(None, max_length=128)

    @field_validator("name")
    @classmethod
    def check_name(cls, v: str) -> str:
        if not _IDENT_RE.fullmatch(v):
            raise ValueError("VLAN name may only contain letters, digits, and _ . - / :")
        return v

    @field_validator("port")
    @classmethod
    def check_port(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not _IDENT_RE.fullmatch(v):
            raise ValueError("port contains invalid characters")
        return v

    @field_validator("allowed_vlans")
    @classmethod
    def check_allowed_vlans(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        normalized: list[str] = []
        for part in v.split(","):
            p = part.strip()
            if "-" in p:
                bounds = [b.strip() for b in p.split("-")]
                if len(bounds) != 2 or not bounds[0].isdigit() or not bounds[1].isdigit():
                    raise ValueError(f"Invalid VLAN range '{p}' in allowed_vlans")
                start_v, end_v = int(bounds[0]), int(bounds[1])
                if not (1 <= start_v <= end_v <= 4094):
                    raise ValueError(f"Invalid VLAN range '{p}' in allowed_vlans (must be 1-4094 with start <= end)")
                normalized.append(f"{start_v}-{end_v}")
            else:
                if not p.isdigit() or not (1 <= int(p) <= 4094):
                    raise ValueError(f"Invalid VLAN ID '{p}' in allowed_vlans (must be 1-4094)")
                normalized.append(str(int(p)))
        return ",".join(normalized)


class GuidedInterfaceParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interface_name: str = Field(..., min_length=1, max_length=64)
    description: str = Field("", max_length=128)
    admin_state: AdminStateEnum = AdminStateEnum.NO_SHUTDOWN
    speed: SpeedEnum = SpeedEnum.AUTO

    @field_validator("interface_name")
    @classmethod
    def check_iface(cls, v: str) -> str:
        if not _IDENT_RE.fullmatch(v):
            raise ValueError("interface_name contains invalid characters")
        return v

    @field_validator("description")
    @classmethod
    def check_desc(cls, v: str) -> str:
        return _validate_safe_text(v, "description", allow_empty=True)


class GuidedRouteParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destination: str
    netmask: str
    next_hop: str
    metric: int = Field(1, ge=1, le=255)
    confirm_default_route: bool = False

    @field_validator("next_hop")
    @classmethod
    def check_nh(cls, v: str) -> str:
        try:
            addr = ipaddress.IPv4Address(v.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid next_hop IPv4 address '{v}'") from exc
        if addr.is_loopback or addr.is_multicast or addr.is_unspecified or int(addr) == 0xFFFFFFFF:
            raise ValueError(
                f"next_hop IPv4 address '{v}' cannot be loopback, multicast, unspecified, or broadcast"
            )
        return str(addr)

    @model_validator(mode="after")
    def check_network_and_default(self) -> "GuidedRouteParams":
        try:
            net = ipaddress.IPv4Network((self.destination.strip(), self.netmask.strip()), strict=True)
        except ValueError as exc:
            raise ValueError(f"Invalid route network/netmask (host bits must be zero): {exc}") from exc
        if net.prefixlen < 8 and not self.confirm_default_route:
            raise ValueError(
                f"Route {net} has prefix shorter than /8 and requires confirm_default_route=true"
            )
        return self


class GuidedAclParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acl_name: str = Field(..., min_length=1, max_length=64)
    action: AclActionEnum = AclActionEnum.PERMIT
    protocol: AclProtocolEnum = AclProtocolEnum.TCP
    source: str = Field(..., min_length=1, max_length=64)
    destination: str = Field(..., min_length=1, max_length=64)
    port: int | None = Field(None, ge=1, le=65535)

    @field_validator("acl_name")
    @classmethod
    def check_acl_name(cls, v: str) -> str:
        if not _HOST_RE.fullmatch(v):
            raise ValueError("acl_name may only contain letters, digits, _ . -")
        return v

    @field_validator("source", "destination")
    @classmethod
    def check_addrs(cls, v: str) -> str:
        return _validate_acl_addr(v, "address")

    @field_validator("port", mode="before")
    @classmethod
    def parse_port(cls, v: Any) -> Any:
        if v is None or v == "" or str(v).lower() == "any":
            return None
        return v

    @model_validator(mode="after")
    def check_port_protocol(self) -> "GuidedAclParams":
        if self.port is not None and self.protocol not in (AclProtocolEnum.TCP, AclProtocolEnum.UDP):
            raise ValueError("port is only allowed when protocol is tcp or udp")
        return self


class GuidedServicesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ntp_primary: str = Field(..., min_length=1, max_length=253)
    ntp_secondary: str | None = Field(None, max_length=253)
    dns_primary: str | None = Field(None, max_length=64)
    syslog_host: str | None = Field(None, max_length=64)

    @field_validator("ntp_primary")
    @classmethod
    def check_ntp1(cls, v: str) -> str:
        return _validate_ip_or_host(v, "ntp_primary")

    @field_validator("ntp_secondary")
    @classmethod
    def check_ntp2(cls, v: str | None) -> str | None:
        if not v:
            return None
        return _validate_ip_or_host(v, "ntp_secondary")

    @field_validator("dns_primary", "syslog_host")
    @classmethod
    def check_ip_only(cls, v: str | None) -> str | None:
        if not v:
            return None
        try:
            ipaddress.ip_address(v.strip())
            return v.strip()
        except ValueError as exc:
            raise ValueError(f"Must be a valid IP address: '{v}'") from exc


class GuidedHostnameParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hostname: str = Field(..., min_length=1, max_length=63)
    banner_motd: str = Field("", max_length=255)

    @field_validator("hostname")
    @classmethod
    def check_hostname(cls, v: str) -> str:
        if not _HOST_RE.fullmatch(v):
            raise ValueError("hostname may only contain letters, digits, _ . -")
        return v

    @field_validator("banner_motd")
    @classmethod
    def check_banner(cls, v: str) -> str:
        return _validate_safe_text(v, "banner_motd", allow_empty=True)


GUIDED_SCHEMA_MAP: dict[str, type[BaseModel]] = {
    "vlan": GuidedVlanParams,
    "interface": GuidedInterfaceParams,
    "route": GuidedRouteParams,
    "acl": GuidedAclParams,
    "services": GuidedServicesParams,
    "hostname": GuidedHostnameParams,
}


def validate_guided_params(feature: str, params: dict[str, Any] | None) -> BaseModel:
    """Validate guided_feature and guided_params against strict per-feature Pydantic schemas."""
    schema_cls = GUIDED_SCHEMA_MAP.get(feature)
    if not schema_cls:
        raise ValueError(f"Unsupported guided_feature '{feature}'")
    return schema_cls.model_validate(params or {})


# ── ConfigTemplate Schemas ───────────────────────────────────────
class ConfigTemplateBase(BaseModel):
    name: str = Field(..., max_length=100)
    description: str | None = Field(None, max_length=255)
    vendor: str = Field("cisco_ios", max_length=50)
    content: str
    variables_schema: dict | None = None


class ConfigTemplateCreate(ConfigTemplateBase):
    pass


class ConfigTemplateUpdate(BaseModel):
    name: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=255)
    vendor: str | None = Field(None, max_length=50)
    content: str | None = None
    variables_schema: dict | None = None


class ConfigTemplatePreviewRequest(BaseModel):
    template_id: int | None = None
    content: str | None = None
    template_content: str | None = None
    variables: dict = Field(default_factory=dict)


class ConfigTemplatePreviewResponse(BaseModel):
    rendered_config: str
    variables_used: dict | None = None
    errors: list[str] | None = None


class ConfigTemplateResponse(ConfigTemplateBase):
    id: int
    created_by_id: int | None = None
    created_by_name: str | None = None
    created_by_email: str | None = None
    job_type_label: str | None = None
    target_devices: list[str] | None = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── ConfigBackup Schemas ─────────────────────────────────────────
class ConfigBackupResponse(BaseModel):
    id: int
    device_id: int
    backup_type: str
    job_id: int | None = None
    created_at: datetime
    config_text: str

    model_config = {"from_attributes": True}


# ── ConfigResult Schemas ─────────────────────────────────────────
class ConfigResultResponse(BaseModel):
    id: int
    job_id: int
    device_id: int
    status: str
    rendered_config: str | None = None
    output_log: str | None = None
    error_message: str | None = None
    execution_duration_ms: int | None = None
    backup_id: int | None = None
    executed_at: datetime

    model_config = {"from_attributes": True}


# ── ConfigJob Schemas ────────────────────────────────────────────
class ConfigJobCreate(BaseModel):
    template_id: int | None = None
    raw_commands: str | None = None
    device_ids: list[int] = Field(..., min_length=1)
    variables: dict | None = Field(default_factory=dict)
    stop_on_failure: bool = False
    credential_id: int | None = None
    guided_feature: str | None = None
    guided_params: dict | None = None
    skip_interface_check: bool = False
    confirm_risky: bool = False


class ConfigDiffPreviewRequest(BaseModel):
    device_id: int
    template_id: int | None = None
    raw_commands: str | None = None
    variables: dict = Field(default_factory=dict)
    guided_feature: str | None = None
    guided_params: dict | None = None
    skip_interface_check: bool = False
    confirm_risky: bool = False


class ConfigDiffPreviewResponse(BaseModel):
    device_id: int
    hostname: str
    baseline_source: str  # "latest_backup", "clean_state"
    candidate_config: str
    diff: str


class ConfigRollbackRequest(BaseModel):
    confirm: bool = False
    preview_hash: str | None = None


class SkippedRollbackLine(BaseModel):
    line: str
    reason: str


class ConfigRollbackResponse(BaseModel):
    mode: str = "executed"  # "preview" | "executed"
    message: str
    rollback_job_id: str | None = None
    target_device_id: int
    backup_id: int
    commands: str | None = None
    diff: str | None = None
    drift_warning: str | None = None
    skipped_lines: list[SkippedRollbackLine] = Field(default_factory=list)
    preview_hash: str | None = None


class ConfigJobResponse(BaseModel):
    id: int
    job_id: str
    template_id: int | None = None
    raw_commands: str | None = None
    variables: dict | None = None
    status: str
    total_devices: int
    success_count: int
    failed_count: int
    created_by_id: int | None = None
    created_by_name: str | None = None
    created_by_email: str | None = None
    job_type_label: str | None = None
    target_devices: list[str] | None = Field(default_factory=list)
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    results: list[ConfigResultResponse] | None = Field(default_factory=list)

    model_config = {"from_attributes": True}


class PreflightRequest(BaseModel):
    device_ids: list[int] = Field(..., min_length=1)
    credential_id: int | None = None
    test_login: bool = False


class PreflightDeviceStatus(BaseModel):
    device_id: int
    hostname: str
    status: str  # ready, missing_credential, vendor_unsupported, host_key_unapproved, needs_review, device_locked, login_failed
    detail: str | None = None


class PreflightResponse(BaseModel):
    all_ready: bool
    devices: list[PreflightDeviceStatus]
