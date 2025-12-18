"""Pydantic models for database entities and API schemas."""

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


# ============================================================================
# User Models
# ============================================================================


class UserBase(BaseModel):
    """Base user fields."""

    email: EmailStr
    name: Optional[str] = None
    avatar_url: Optional[str] = None


class UserCreate(UserBase):
    """Create user from Clerk webhook."""

    clerk_id: str


class User(UserBase):
    """User response model."""

    id: UUID
    clerk_id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# Organization Models
# ============================================================================


class OrganizationBase(BaseModel):
    """Base organization fields."""

    name: str
    slug: str


class OrganizationCreate(OrganizationBase):
    """Create organization."""

    pass


class Organization(OrganizationBase):
    """Organization response model."""

    id: UUID
    owner_id: UUID
    created_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# Integration Models
# ============================================================================


class IntegrationBase(BaseModel):
    """Base integration fields."""

    slug: str
    name: str
    description: Optional[str] = None
    icon_url: Optional[str] = None
    category: str
    auth_type: str  # 'oauth', 'api_key', 'connection_string'
    config_schema: Optional[dict[str, Any]] = None


class Integration(IntegrationBase):
    """Integration catalog entry."""

    id: UUID
    is_active: bool

    class Config:
        from_attributes = True


class UserIntegrationBase(BaseModel):
    """Base user integration fields."""

    pass


class UserIntegrationConnect(BaseModel):
    """Request to connect an integration."""

    credentials: dict[str, str]  # e.g., {"api_key": "sk_..."} or {"connection_string": "..."}


class UserIntegration(BaseModel):
    """User's connected integration."""

    id: UUID
    organization_id: UUID
    integration_id: UUID
    integration: Optional[Integration] = None
    status: str  # 'pending', 'connected', 'error', 'disconnected'
    last_sync_at: Optional[datetime] = None
    error_message: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# Finding Models
# ============================================================================


class FindingBase(BaseModel):
    """Base finding fields."""

    source: str
    type: str  # 'insight', 'anomaly', 'trend', 'alert'
    content: str
    confidence: float = Field(ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class FindingCreate(FindingBase):
    """Create finding (from agent sync)."""

    id: UUID
    user_integration_id: Optional[UUID] = None


class Finding(FindingBase):
    """Finding response model."""

    id: UUID
    organization_id: UUID
    user_integration_id: Optional[UUID] = None
    is_read: bool = False
    is_dismissed: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class FindingUpdate(BaseModel):
    """Update finding (mark read/dismissed)."""

    is_read: Optional[bool] = None
    is_dismissed: Optional[bool] = None


class FindingsResponse(BaseModel):
    """Paginated findings response."""

    findings: list[Finding]
    total: int
    page: int
    per_page: int


# ============================================================================
# Indicator Config Models
# ============================================================================


class IndicatorConfigBase(BaseModel):
    """Base indicator config fields."""

    indicator_type: str
    threshold_value: float
    comparison: str  # 'gt', 'gte', 'lt', 'lte', 'eq'
    severity: str = "warning"  # 'info', 'warning', 'critical'
    is_enabled: bool = True


class IndicatorConfigCreate(IndicatorConfigBase):
    """Create indicator config."""

    pass


class IndicatorConfigUpdate(BaseModel):
    """Update indicator config."""

    threshold_value: Optional[float] = None
    comparison: Optional[str] = None
    severity: Optional[str] = None
    is_enabled: Optional[bool] = None


class IndicatorConfig(IndicatorConfigBase):
    """Indicator config response model."""

    id: UUID
    organization_id: UUID

    class Config:
        from_attributes = True


# ============================================================================
# Agent Models
# ============================================================================


class AgentRun(BaseModel):
    """Agent run record."""

    id: UUID
    organization_id: UUID
    user_integration_id: UUID
    agent_type: str
    status: str  # 'running', 'completed', 'failed'
    findings_count: int = 0
    started_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None

    class Config:
        from_attributes = True


class AgentStatus(BaseModel):
    """Agent status for a specific integration."""

    integration_slug: str
    is_connected: bool
    last_run: Optional[AgentRun] = None
    is_running: bool = False


class AgentRunRequest(BaseModel):
    """Request to run an agent."""

    pass  # No additional fields needed; agent type is in URL


# ============================================================================
# Stats Models
# ============================================================================


class Stats(BaseModel):
    """Overall statistics."""

    total_findings: int
    findings_by_type: dict[str, int]
    findings_by_source: dict[str, int]
    connected_integrations: int
    agent_runs_today: int
