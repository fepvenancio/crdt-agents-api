"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import agents, auth, findings, indicators, integrations, webhooks
from src.core.config import get_settings

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    logger.info("Starting CRDT Agents API...")
    yield
    logger.info("Shutting down CRDT Agents API...")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        description="API for AI-powered business data analysis using CRDTs",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routers
    api_prefix = settings.api_prefix

    app.include_router(
        webhooks.router,
        prefix=f"{api_prefix}/webhooks",
        tags=["webhooks"],
    )
    app.include_router(
        auth.router,
        prefix=f"{api_prefix}/auth",
        tags=["auth"],
    )
    app.include_router(
        integrations.router,
        prefix=f"{api_prefix}",
        tags=["integrations"],
    )
    app.include_router(
        findings.router,
        prefix=f"{api_prefix}/findings",
        tags=["findings"],
    )
    app.include_router(
        agents.router,
        prefix=f"{api_prefix}/agents",
        tags=["agents"],
    )
    app.include_router(
        indicators.router,
        prefix=f"{api_prefix}/indicators",
        tags=["indicators"],
    )

    @app.get("/health")
    async def health_check():
        """Health check endpoint."""
        return {"status": "healthy", "service": "crdt-agents-api"}

    return app


# Create app instance
app = create_app()
