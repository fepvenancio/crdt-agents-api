"""Indicator configuration endpoints."""

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter

from src.api.dependencies import CurrentUserIdDep, SupabaseDep
from src.core.exceptions import NotFoundError
from src.db.models import IndicatorConfig, IndicatorConfigCreate, IndicatorConfigUpdate

logger = logging.getLogger(__name__)
router = APIRouter()


# Default indicators with their default thresholds
DEFAULT_INDICATORS = [
    {
        "indicator_type": "churn_rate",
        "threshold_value": 5.0,
        "comparison": "gt",
        "severity": "critical",
        "description": "Alert when monthly churn rate exceeds threshold",
    },
    {
        "indicator_type": "payment_failure_rate",
        "threshold_value": 10.0,
        "comparison": "gt",
        "severity": "warning",
        "description": "Alert when payment failure rate exceeds threshold",
    },
    {
        "indicator_type": "mrr_drop",
        "threshold_value": 10.0,
        "comparison": "gt",
        "severity": "critical",
        "description": "Alert when MRR drops by more than threshold percent",
    },
    {
        "indicator_type": "data_quality_null_rate",
        "threshold_value": 50.0,
        "comparison": "gt",
        "severity": "warning",
        "description": "Alert when column NULL rate exceeds threshold",
    },
    {
        "indicator_type": "large_charge_multiplier",
        "threshold_value": 3.0,
        "comparison": "gt",
        "severity": "info",
        "description": "Flag charges larger than X times average",
    },
]


async def _get_user_org_id(db, clerk_id: str) -> UUID:
    """Get user's primary organization ID."""
    user_result = db.table("users").select("id").eq("clerk_id", clerk_id).execute()
    if not user_result.data:
        raise NotFoundError("User")

    user_id = user_result.data[0]["id"]

    org_result = (
        db.table("organization_members")
        .select("organization_id")
        .eq("user_id", user_id)
        .eq("role", "owner")
        .limit(1)
        .execute()
    )

    if not org_result.data:
        raise NotFoundError("Organization")

    return org_result.data[0]["organization_id"]


@router.get("", response_model=list[dict[str, Any]])
async def list_indicators(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> list[dict[str, Any]]:
    """
    List all indicator configurations.

    Returns both user-configured and default indicators.
    """
    org_id = await _get_user_org_id(db, user_id)

    # Get user's custom configurations
    result = (
        db.table("indicator_configs")
        .select("*")
        .eq("organization_id", str(org_id))
        .execute()
    )

    user_configs = {c["indicator_type"]: c for c in (result.data or [])}

    # Merge with defaults
    indicators = []
    for default in DEFAULT_INDICATORS:
        indicator_type = default["indicator_type"]

        if indicator_type in user_configs:
            # User has customized this indicator
            config = user_configs[indicator_type]
            indicators.append({
                **config,
                "description": default["description"],
                "is_customized": True,
            })
        else:
            # Use default
            indicators.append({
                "indicator_type": indicator_type,
                "threshold_value": default["threshold_value"],
                "comparison": default["comparison"],
                "severity": default["severity"],
                "description": default["description"],
                "is_enabled": True,
                "is_customized": False,
            })

    return indicators


@router.get("/{indicator_type}")
async def get_indicator(
    indicator_type: str,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> dict[str, Any]:
    """Get a specific indicator configuration."""
    org_id = await _get_user_org_id(db, user_id)

    # Find default
    default = next(
        (d for d in DEFAULT_INDICATORS if d["indicator_type"] == indicator_type),
        None,
    )

    if not default:
        raise NotFoundError("Indicator")

    # Check for user config
    result = (
        db.table("indicator_configs")
        .select("*")
        .eq("organization_id", str(org_id))
        .eq("indicator_type", indicator_type)
        .execute()
    )

    if result.data:
        config = result.data[0]
        return {
            **config,
            "description": default["description"],
            "is_customized": True,
        }

    return {
        "indicator_type": indicator_type,
        "threshold_value": default["threshold_value"],
        "comparison": default["comparison"],
        "severity": default["severity"],
        "description": default["description"],
        "is_enabled": True,
        "is_customized": False,
    }


@router.put("/{indicator_type}", response_model=IndicatorConfig)
async def update_indicator(
    indicator_type: str,
    body: IndicatorConfigUpdate,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> IndicatorConfig:
    """
    Update an indicator configuration.

    Creates a custom configuration if one doesn't exist.
    """
    org_id = await _get_user_org_id(db, user_id)

    # Validate indicator type exists
    default = next(
        (d for d in DEFAULT_INDICATORS if d["indicator_type"] == indicator_type),
        None,
    )

    if not default:
        raise NotFoundError("Indicator")

    # Check for existing config
    existing = (
        db.table("indicator_configs")
        .select("*")
        .eq("organization_id", str(org_id))
        .eq("indicator_type", indicator_type)
        .execute()
    )

    # Build update/insert data
    data = {
        "organization_id": str(org_id),
        "indicator_type": indicator_type,
        "threshold_value": body.threshold_value if body.threshold_value is not None else default["threshold_value"],
        "comparison": body.comparison if body.comparison is not None else default["comparison"],
        "severity": body.severity if body.severity is not None else default["severity"],
        "is_enabled": body.is_enabled if body.is_enabled is not None else True,
    }

    if existing.data:
        # Update existing
        result = (
            db.table("indicator_configs")
            .update(data)
            .eq("id", existing.data[0]["id"])
            .execute()
        )
    else:
        # Insert new
        result = db.table("indicator_configs").insert(data).execute()

    return result.data[0]


@router.delete("/{indicator_type}")
async def reset_indicator(
    indicator_type: str,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> dict[str, Any]:
    """
    Reset an indicator to default settings.

    Deletes the custom configuration if one exists.
    """
    org_id = await _get_user_org_id(db, user_id)

    # Validate indicator type exists
    default = next(
        (d for d in DEFAULT_INDICATORS if d["indicator_type"] == indicator_type),
        None,
    )

    if not default:
        raise NotFoundError("Indicator")

    # Delete custom config
    db.table("indicator_configs").delete().eq(
        "organization_id", str(org_id)
    ).eq("indicator_type", indicator_type).execute()

    return {
        "reset": True,
        "indicator_type": indicator_type,
        "default_threshold": default["threshold_value"],
    }
