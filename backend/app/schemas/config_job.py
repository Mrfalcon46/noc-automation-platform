"""
ConfigTemplate, ConfigBackup, ConfigJob, and ConfigResult Pydantic Schemas.
"""

from datetime import datetime

from pydantic import BaseModel, Field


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


class ConfigDiffPreviewRequest(BaseModel):
    device_id: int
    template_id: int | None = None
    raw_commands: str | None = None
    variables: dict = Field(default_factory=dict)
    guided_feature: str | None = None
    guided_params: dict | None = None


class ConfigDiffPreviewResponse(BaseModel):
    device_id: int
    hostname: str
    baseline_source: str  # "latest_backup", "clean_state"
    candidate_config: str
    diff: str


class ConfigRollbackResponse(BaseModel):
    message: str
    rollback_job_id: str
    target_device_id: int
    backup_id: int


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
