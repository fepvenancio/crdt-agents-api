"""FastAPI dependency injection."""

from typing import Annotated

from fastapi import Depends
from supabase import Client

from src.core.config import Settings, get_settings
from src.core.security import (
    CredentialEncryption,
    get_credential_encryption,
    get_current_user_id,
)
from src.db.supabase import get_supabase_client

# Type aliases for common dependencies
SettingsDep = Annotated[Settings, Depends(get_settings)]
SupabaseDep = Annotated[Client, Depends(get_supabase_client)]
CurrentUserIdDep = Annotated[str, Depends(get_current_user_id)]
EncryptionDep = Annotated[CredentialEncryption, Depends(get_credential_encryption)]
