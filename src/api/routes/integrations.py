"""Integration marketplace and connection endpoints."""

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter

from src.api.dependencies import CurrentUserIdDep, EncryptionDep, SupabaseDep
from src.core.exceptions import ConflictError, NotFoundError
from src.db.models import Integration, UserIntegration, UserIntegrationConnect

logger = logging.getLogger(__name__)
router = APIRouter()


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


# ============================================================================
# Marketplace Endpoints
# ============================================================================


@router.get("/integrations", response_model=list[Integration])
async def list_integrations(
    db: SupabaseDep,
) -> list[Integration]:
    """
    List all available integrations in the marketplace.

    No authentication required.
    """
    result = db.table("integrations").select("*").eq("is_active", True).execute()
    return result.data or []


@router.get("/integrations/{slug}", response_model=Integration)
async def get_integration(
    slug: str,
    db: SupabaseDep,
) -> Integration:
    """Get integration details by slug."""
    result = (
        db.table("integrations")
        .select("*")
        .eq("slug", slug)
        .eq("is_active", True)
        .execute()
    )

    if not result.data:
        raise NotFoundError("Integration")

    return result.data[0]


# ============================================================================
# User Integration Endpoints
# ============================================================================


@router.get("/me/integrations", response_model=list[UserIntegration])
async def list_my_integrations(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> list[UserIntegration]:
    """List current user's connected integrations."""
    org_id = await _get_user_org_id(db, user_id)

    result = (
        db.table("user_integrations")
        .select("*, integrations(*)")
        .eq("organization_id", str(org_id))
        .neq("status", "disconnected")
        .execute()
    )

    # Transform the nested integration data
    integrations = []
    for item in result.data or []:
        item["integration"] = item.pop("integrations", None)
        integrations.append(item)

    return integrations


@router.post("/me/integrations/{slug}/connect", response_model=UserIntegration)
async def connect_integration(
    slug: str,
    body: UserIntegrationConnect,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
    encryption: EncryptionDep,
) -> UserIntegration:
    """
    Connect an integration with provided credentials.

    Credentials are encrypted before storage.
    """
    org_id = await _get_user_org_id(db, user_id)

    # Get integration
    integration_result = (
        db.table("integrations")
        .select("id")
        .eq("slug", slug)
        .eq("is_active", True)
        .execute()
    )

    if not integration_result.data:
        raise NotFoundError("Integration")

    integration_id = integration_result.data[0]["id"]

    # Check if already connected
    existing = (
        db.table("user_integrations")
        .select("id, status")
        .eq("organization_id", str(org_id))
        .eq("integration_id", integration_id)
        .execute()
    )

    if existing.data and existing.data[0]["status"] == "connected":
        raise ConflictError("Integration already connected")

    # Create or update user_integration
    if existing.data:
        # Update existing (reconnect)
        user_integration_id = existing.data[0]["id"]
        db.table("user_integrations").update({
            "status": "connected",
            "error_message": None,
        }).eq("id", user_integration_id).execute()
    else:
        # Create new
        result = db.table("user_integrations").insert({
            "organization_id": str(org_id),
            "integration_id": integration_id,
            "status": "connected",
        }).execute()
        user_integration_id = result.data[0]["id"]

    # Encrypt and store credentials
    encrypted = encryption.encrypt(body.credentials)

    # Check if credentials exist
    cred_exists = (
        db.table("credentials")
        .select("id")
        .eq("user_integration_id", user_integration_id)
        .execute()
    )

    if cred_exists.data:
        db.table("credentials").update({
            "encrypted_data": encrypted.hex(),  # Store as hex string
        }).eq("user_integration_id", user_integration_id).execute()
    else:
        db.table("credentials").insert({
            "user_integration_id": user_integration_id,
            "encrypted_data": encrypted.hex(),
        }).execute()

    logger.info(f"Connected integration {slug} for org {org_id}")

    # Return updated user_integration
    result = (
        db.table("user_integrations")
        .select("*, integrations(*)")
        .eq("id", user_integration_id)
        .execute()
    )

    item = result.data[0]
    item["integration"] = item.pop("integrations", None)
    return item


@router.delete("/me/integrations/{slug}")
async def disconnect_integration(
    slug: str,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> dict[str, Any]:
    """Disconnect an integration."""
    org_id = await _get_user_org_id(db, user_id)

    # Get integration
    integration_result = (
        db.table("integrations")
        .select("id")
        .eq("slug", slug)
        .execute()
    )

    if not integration_result.data:
        raise NotFoundError("Integration")

    integration_id = integration_result.data[0]["id"]

    # Update status to disconnected
    result = (
        db.table("user_integrations")
        .update({"status": "disconnected"})
        .eq("organization_id", str(org_id))
        .eq("integration_id", integration_id)
        .execute()
    )

    if not result.data:
        raise NotFoundError("User integration")

    # Delete credentials
    user_integration_id = result.data[0]["id"]
    db.table("credentials").delete().eq(
        "user_integration_id", user_integration_id
    ).execute()

    logger.info(f"Disconnected integration {slug} for org {org_id}")

    return {"disconnected": True}


@router.get("/me/integrations/{slug}/status")
async def get_integration_status(
    slug: str,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> dict[str, Any]:
    """Get integration connection status."""
    org_id = await _get_user_org_id(db, user_id)

    # Get integration
    integration_result = (
        db.table("integrations")
        .select("id")
        .eq("slug", slug)
        .execute()
    )

    if not integration_result.data:
        raise NotFoundError("Integration")

    integration_id = integration_result.data[0]["id"]

    # Get user integration status
    result = (
        db.table("user_integrations")
        .select("status, last_sync_at, error_message")
        .eq("organization_id", str(org_id))
        .eq("integration_id", integration_id)
        .execute()
    )

    if not result.data:
        return {
            "connected": False,
            "status": "not_connected",
        }

    data = result.data[0]
    return {
        "connected": data["status"] == "connected",
        "status": data["status"],
        "last_sync_at": data["last_sync_at"],
        "error_message": data["error_message"],
    }
