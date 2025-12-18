"""Supabase client setup."""

from functools import lru_cache

from supabase import Client, create_client

from src.core.config import Settings, get_settings


@lru_cache
def get_supabase_client(settings: Settings | None = None) -> Client:
    """
    Get cached Supabase client.

    Uses the anon key by default (respects RLS).
    """
    if settings is None:
        settings = get_settings()

    return create_client(settings.supabase_url, settings.supabase_key)


@lru_cache
def get_supabase_admin_client(settings: Settings | None = None) -> Client:
    """
    Get cached Supabase admin client.

    Uses the service role key (bypasses RLS). Use carefully.
    """
    if settings is None:
        settings = get_settings()

    if not settings.supabase_service_key:
        raise ValueError("SUPABASE_SERVICE_KEY not configured")

    return create_client(settings.supabase_url, settings.supabase_service_key)
