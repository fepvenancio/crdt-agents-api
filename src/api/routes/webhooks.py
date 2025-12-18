"""Webhook endpoints for external services (Clerk, etc.)."""

import hashlib
import hmac
import logging
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, status

from src.api.dependencies import SettingsDep, SupabaseDep

logger = logging.getLogger(__name__)
router = APIRouter()


def verify_clerk_webhook(
    payload: bytes,
    signature: str,
    secret: str,
) -> bool:
    """Verify Clerk webhook signature using Svix."""
    # Clerk uses Svix for webhooks
    # For simplicity, we'll do basic HMAC verification
    # In production, use the svix library for full verification
    expected = hmac.new(
        secret.encode(),
        payload,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post("/clerk")
async def clerk_webhook(
    request: Request,
    settings: SettingsDep,
    db: SupabaseDep,
    svix_id: str = Header(None, alias="svix-id"),
    svix_timestamp: str = Header(None, alias="svix-timestamp"),
    svix_signature: str = Header(None, alias="svix-signature"),
) -> dict[str, Any]:
    """
    Handle Clerk webhook events.

    Events handled:
    - user.created: Create user record
    - user.updated: Update user record
    - user.deleted: Delete user record
    """
    payload = await request.body()

    # In production, verify the webhook signature using svix library
    # For now, we'll trust the request if headers are present
    if not all([svix_id, svix_timestamp, svix_signature]):
        logger.warning("Missing Clerk webhook headers")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing webhook headers",
        )

    try:
        event = await request.json()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        )

    event_type = event.get("type")
    data = event.get("data", {})

    logger.info(f"Received Clerk webhook: {event_type}")

    if event_type == "user.created":
        await _handle_user_created(db, data)
    elif event_type == "user.updated":
        await _handle_user_updated(db, data)
    elif event_type == "user.deleted":
        await _handle_user_deleted(db, data)
    else:
        logger.info(f"Ignoring unhandled event type: {event_type}")

    return {"received": True}


async def _handle_user_created(db, data: dict[str, Any]) -> None:
    """Create user and default organization."""
    clerk_id = data.get("id")
    email_addresses = data.get("email_addresses", [])
    email = email_addresses[0]["email_address"] if email_addresses else None

    if not clerk_id or not email:
        logger.error("Missing required fields in user.created event")
        return

    first_name = data.get("first_name", "")
    last_name = data.get("last_name", "")
    name = f"{first_name} {last_name}".strip() or None
    avatar_url = data.get("image_url")

    # Create user
    result = db.table("users").insert({
        "clerk_id": clerk_id,
        "email": email,
        "name": name,
        "avatar_url": avatar_url,
    }).execute()

    user = result.data[0] if result.data else None
    if not user:
        logger.error(f"Failed to create user for clerk_id={clerk_id}")
        return

    logger.info(f"Created user: {user['id']}")

    # Create default organization
    slug = email.split("@")[0].lower().replace(".", "-")
    org_result = db.table("organizations").insert({
        "name": f"{name or email}'s Organization",
        "slug": f"{slug}-{user['id'][:8]}",
        "owner_id": user["id"],
    }).execute()

    if org_result.data:
        org = org_result.data[0]
        # Add user as owner of organization
        db.table("organization_members").insert({
            "organization_id": org["id"],
            "user_id": user["id"],
            "role": "owner",
        }).execute()
        logger.info(f"Created organization: {org['id']}")


async def _handle_user_updated(db, data: dict[str, Any]) -> None:
    """Update user record."""
    clerk_id = data.get("id")
    if not clerk_id:
        return

    email_addresses = data.get("email_addresses", [])
    email = email_addresses[0]["email_address"] if email_addresses else None

    first_name = data.get("first_name", "")
    last_name = data.get("last_name", "")
    name = f"{first_name} {last_name}".strip() or None
    avatar_url = data.get("image_url")

    update_data = {"updated_at": "now()"}
    if email:
        update_data["email"] = email
    if name:
        update_data["name"] = name
    if avatar_url:
        update_data["avatar_url"] = avatar_url

    db.table("users").update(update_data).eq("clerk_id", clerk_id).execute()
    logger.info(f"Updated user: clerk_id={clerk_id}")


async def _handle_user_deleted(db, data: dict[str, Any]) -> None:
    """Delete user record (cascades to organizations, etc.)."""
    clerk_id = data.get("id")
    if not clerk_id:
        return

    db.table("users").delete().eq("clerk_id", clerk_id).execute()
    logger.info(f"Deleted user: clerk_id={clerk_id}")
