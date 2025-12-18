"""Authentication endpoints."""

import logging
from typing import Any

from fastapi import APIRouter

from src.api.dependencies import CurrentUserIdDep, SupabaseDep
from src.core.exceptions import NotFoundError
from src.db.models import Organization, User

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/me", response_model=dict[str, Any])
async def get_current_user(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> dict[str, Any]:
    """
    Get current authenticated user.

    Returns user profile and their organizations.
    """
    # Get user by Clerk ID
    result = db.table("users").select("*").eq("clerk_id", user_id).execute()

    if not result.data:
        raise NotFoundError("User")

    user = result.data[0]

    # Get user's organizations
    org_result = (
        db.table("organization_members")
        .select("organization_id, role, organizations(*)")
        .eq("user_id", user["id"])
        .execute()
    )

    organizations = []
    for membership in org_result.data or []:
        org = membership.get("organizations")
        if org:
            organizations.append({
                **org,
                "role": membership["role"],
            })

    return {
        "user": user,
        "organizations": organizations,
    }


@router.get("/me/organization", response_model=Organization)
async def get_current_organization(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> Organization:
    """
    Get current user's primary organization.

    Returns the first organization where user is owner.
    """
    # Get user
    user_result = db.table("users").select("id").eq("clerk_id", user_id).execute()
    if not user_result.data:
        raise NotFoundError("User")

    internal_user_id = user_result.data[0]["id"]

    # Get first organization where user is owner
    org_result = (
        db.table("organization_members")
        .select("organizations(*)")
        .eq("user_id", internal_user_id)
        .eq("role", "owner")
        .limit(1)
        .execute()
    )

    if not org_result.data or not org_result.data[0].get("organizations"):
        raise NotFoundError("Organization")

    return org_result.data[0]["organizations"]
