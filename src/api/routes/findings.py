"""Findings endpoints."""

import logging
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Query

from src.api.dependencies import CurrentUserIdDep, SupabaseDep
from src.core.exceptions import NotFoundError
from src.db.models import Finding, FindingsResponse, FindingUpdate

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


@router.get("", response_model=FindingsResponse)
async def list_findings(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    type: Optional[str] = Query(None, description="Filter by type: insight, anomaly, trend, alert"),
    source: Optional[str] = Query(None, description="Filter by source: stripe, postgres"),
    is_read: Optional[bool] = Query(None, description="Filter by read status"),
    is_dismissed: Optional[bool] = Query(None, description="Filter by dismissed status"),
) -> FindingsResponse:
    """
    List findings with pagination and filtering.

    Findings are ordered by creation date (newest first).
    """
    org_id = await _get_user_org_id(db, user_id)

    # Build query
    query = db.table("findings").select("*", count="exact").eq(
        "organization_id", str(org_id)
    )

    # Apply filters
    if type:
        query = query.eq("type", type)
    if source:
        query = query.eq("source", source)
    if is_read is not None:
        query = query.eq("is_read", is_read)
    if is_dismissed is not None:
        query = query.eq("is_dismissed", is_dismissed)

    # Apply pagination
    offset = (page - 1) * per_page
    query = query.order("created_at", desc=True).range(offset, offset + per_page - 1)

    result = query.execute()

    return FindingsResponse(
        findings=result.data or [],
        total=result.count or 0,
        page=page,
        per_page=per_page,
    )


@router.get("/summary")
async def get_findings_summary(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> dict:
    """Get summary statistics of findings."""
    org_id = await _get_user_org_id(db, user_id)

    # Get all findings for counting
    result = (
        db.table("findings")
        .select("type, source, is_read, is_dismissed")
        .eq("organization_id", str(org_id))
        .execute()
    )

    findings = result.data or []

    # Calculate stats
    by_type = {}
    by_source = {}
    unread_count = 0

    for f in findings:
        # Count by type
        t = f["type"]
        by_type[t] = by_type.get(t, 0) + 1

        # Count by source
        s = f["source"]
        by_source[s] = by_source.get(s, 0) + 1

        # Count unread
        if not f["is_read"] and not f["is_dismissed"]:
            unread_count += 1

    return {
        "total": len(findings),
        "unread": unread_count,
        "by_type": by_type,
        "by_source": by_source,
    }


@router.get("/{finding_id}", response_model=Finding)
async def get_finding(
    finding_id: UUID,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> Finding:
    """Get a single finding by ID."""
    org_id = await _get_user_org_id(db, user_id)

    result = (
        db.table("findings")
        .select("*")
        .eq("id", str(finding_id))
        .eq("organization_id", str(org_id))
        .execute()
    )

    if not result.data:
        raise NotFoundError("Finding")

    return result.data[0]


@router.patch("/{finding_id}", response_model=Finding)
async def update_finding(
    finding_id: UUID,
    body: FindingUpdate,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> Finding:
    """Update a finding (mark as read/dismissed)."""
    org_id = await _get_user_org_id(db, user_id)

    # Build update data
    update_data = {}
    if body.is_read is not None:
        update_data["is_read"] = body.is_read
    if body.is_dismissed is not None:
        update_data["is_dismissed"] = body.is_dismissed

    if not update_data:
        # Nothing to update, just return current
        return await get_finding(finding_id, user_id, db)

    result = (
        db.table("findings")
        .update(update_data)
        .eq("id", str(finding_id))
        .eq("organization_id", str(org_id))
        .execute()
    )

    if not result.data:
        raise NotFoundError("Finding")

    return result.data[0]


@router.post("/mark-all-read")
async def mark_all_read(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> dict:
    """Mark all findings as read."""
    org_id = await _get_user_org_id(db, user_id)

    result = (
        db.table("findings")
        .update({"is_read": True})
        .eq("organization_id", str(org_id))
        .eq("is_read", False)
        .execute()
    )

    return {"marked_read": len(result.data) if result.data else 0}
