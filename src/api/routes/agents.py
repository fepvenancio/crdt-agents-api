"""Agent management endpoints."""

import asyncio
import logging
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query

from src.api.dependencies import CurrentUserIdDep, EncryptionDep, SupabaseDep
from src.core.exceptions import NotFoundError, ValidationError
from src.db.models import AgentRun, AgentStatus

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


@router.get("/status", response_model=list[AgentStatus])
async def get_agent_status(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> list[AgentStatus]:
    """Get status of all agents for connected integrations."""
    org_id = await _get_user_org_id(db, user_id)

    # Get connected integrations
    integrations_result = (
        db.table("user_integrations")
        .select("id, integration_id, status, integrations(slug)")
        .eq("organization_id", str(org_id))
        .eq("status", "connected")
        .execute()
    )

    statuses = []
    for ui in integrations_result.data or []:
        integration = ui.get("integrations", {})
        slug = integration.get("slug") if integration else None

        if not slug:
            continue

        # Get last run for this integration
        run_result = (
            db.table("agent_runs")
            .select("*")
            .eq("user_integration_id", ui["id"])
            .order("started_at", desc=True)
            .limit(1)
            .execute()
        )

        last_run = run_result.data[0] if run_result.data else None
        is_running = last_run["status"] == "running" if last_run else False

        statuses.append(AgentStatus(
            integration_slug=slug,
            is_connected=True,
            last_run=last_run,
            is_running=is_running,
        ))

    return statuses


@router.post("/{agent_type}/run", response_model=AgentRun)
async def run_agent(
    agent_type: str,
    background_tasks: BackgroundTasks,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
    encryption: EncryptionDep,
) -> AgentRun:
    """
    Trigger an agent run.

    Starts the agent in the background and returns the run record.
    """
    org_id = await _get_user_org_id(db, user_id)

    # Validate agent type
    valid_types = ["stripe", "postgres"]
    if agent_type not in valid_types:
        raise ValidationError(f"Invalid agent type. Must be one of: {valid_types}")

    # Get user integration for this agent type
    ui_result = (
        db.table("user_integrations")
        .select("id, integration_id, integrations(slug)")
        .eq("organization_id", str(org_id))
        .eq("status", "connected")
        .execute()
    )

    # Find the matching integration
    user_integration = None
    for ui in ui_result.data or []:
        integration = ui.get("integrations", {})
        if integration and integration.get("slug") == agent_type:
            user_integration = ui
            break

    if not user_integration:
        raise NotFoundError(f"{agent_type} integration not connected")

    user_integration_id = user_integration["id"]

    # Check if already running
    running = (
        db.table("agent_runs")
        .select("id")
        .eq("user_integration_id", user_integration_id)
        .eq("status", "running")
        .execute()
    )

    if running.data:
        raise ValidationError(f"{agent_type} agent is already running")

    # Get credentials
    cred_result = (
        db.table("credentials")
        .select("encrypted_data")
        .eq("user_integration_id", user_integration_id)
        .execute()
    )

    if not cred_result.data:
        raise NotFoundError("Credentials")

    encrypted_hex = cred_result.data[0]["encrypted_data"]
    credentials = encryption.decrypt(bytes.fromhex(encrypted_hex))

    # Create run record
    run_result = (
        db.table("agent_runs")
        .insert({
            "organization_id": str(org_id),
            "user_integration_id": user_integration_id,
            "agent_type": agent_type,
            "status": "running",
        })
        .execute()
    )

    run = run_result.data[0]

    # Start agent in background
    background_tasks.add_task(
        _run_agent_task,
        db,
        run["id"],
        str(org_id),
        user_integration_id,
        agent_type,
        credentials,
    )

    logger.info(f"Started {agent_type} agent run: {run['id']}")

    return run


async def _run_agent_task(
    db,
    run_id: str,
    org_id: str,
    user_integration_id: str,
    agent_type: str,
    credentials: dict[str, str],
) -> None:
    """Background task to run an agent."""
    from src.crdt.store import InMemoryCRDTStore

    try:
        # Create CRDT store for this run
        store = InMemoryCRDTStore(f"run-{run_id}")

        # Import and create agent
        if agent_type == "stripe":
            from src.agents.stripe_agent import StripeAgent

            # Set API key in environment for the agent
            import os
            os.environ["STRIPE_API_KEY"] = credentials.get("api_key", "")

            agent = StripeAgent(
                agent_id=f"stripe-{org_id}",
                store=store,
            )
        elif agent_type == "postgres":
            from src.agents.postgres_agent import PostgresAgent

            import os
            os.environ["DATABASE_URL"] = credentials.get("connection_string", "")

            agent = PostgresAgent(
                agent_id=f"postgres-{org_id}",
                store=store,
            )
        else:
            raise ValueError(f"Unknown agent type: {agent_type}")

        # Run agent
        await agent.run(max_iterations=5)

        # Sync findings to Supabase
        findings = list(store.get_findings())
        findings_count = 0

        for finding in findings:
            # Insert finding into database
            db.table("findings").upsert({
                "id": finding.id,
                "organization_id": org_id,
                "user_integration_id": user_integration_id,
                "source": finding.source,
                "type": finding.type,
                "content": finding.content,
                "confidence": finding.confidence,
                "metadata": finding.metadata,
            }).execute()
            findings_count += 1

        # Update run as completed
        db.table("agent_runs").update({
            "status": "completed",
            "findings_count": findings_count,
            "completed_at": "now()",
        }).eq("id", run_id).execute()

        # Update last_sync_at on user_integration
        db.table("user_integrations").update({
            "last_sync_at": "now()",
        }).eq("id", user_integration_id).execute()

        logger.info(f"Completed {agent_type} agent run: {run_id}, findings: {findings_count}")

    except Exception as e:
        logger.exception(f"Agent run failed: {run_id}")

        db.table("agent_runs").update({
            "status": "failed",
            "error_message": str(e),
            "completed_at": "now()",
        }).eq("id", run_id).execute()

        db.table("user_integrations").update({
            "status": "error",
            "error_message": str(e),
        }).eq("id", user_integration_id).execute()


@router.get("/runs", response_model=list[AgentRun])
async def list_agent_runs(
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
    limit: int = Query(20, ge=1, le=100),
    agent_type: Optional[str] = Query(None),
) -> list[AgentRun]:
    """List agent run history."""
    org_id = await _get_user_org_id(db, user_id)

    query = (
        db.table("agent_runs")
        .select("*")
        .eq("organization_id", str(org_id))
        .order("started_at", desc=True)
        .limit(limit)
    )

    if agent_type:
        query = query.eq("agent_type", agent_type)

    result = query.execute()

    return result.data or []


@router.get("/runs/{run_id}", response_model=AgentRun)
async def get_agent_run(
    run_id: UUID,
    user_id: CurrentUserIdDep,
    db: SupabaseDep,
) -> AgentRun:
    """Get details of a specific agent run."""
    org_id = await _get_user_org_id(db, user_id)

    result = (
        db.table("agent_runs")
        .select("*")
        .eq("id", str(run_id))
        .eq("organization_id", str(org_id))
        .execute()
    )

    if not result.data:
        raise NotFoundError("Agent run")

    return result.data[0]
