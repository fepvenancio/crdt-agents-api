"""Security utilities: JWT verification, encryption."""

import json
import logging
from typing import Any

import jwt
from cryptography.fernet import Fernet
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.config import Settings, get_settings
from src.core.exceptions import AuthenticationError

logger = logging.getLogger(__name__)

# HTTP Bearer token extractor
security = HTTPBearer()


async def verify_clerk_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """
    Verify Clerk JWT and return claims.

    Clerk JWTs are signed with RS256. For simplicity, we use the secret key
    for verification in development. In production, use JWKS endpoint.
    """
    token = credentials.credentials

    try:
        # Decode without verification first to get the kid
        unverified = jwt.decode(token, options={"verify_signature": False})

        # For now, use HS256 with secret key (simpler setup)
        # In production, fetch public key from Clerk JWKS endpoint
        payload = jwt.decode(
            token,
            settings.clerk_secret_key,
            algorithms=["HS256"],
            options={"verify_aud": False},  # Clerk doesn't always set aud
        )

        return payload

    except jwt.ExpiredSignatureError:
        raise AuthenticationError("Token has expired")
    except jwt.InvalidTokenError as e:
        logger.warning(f"Invalid token: {e}")
        raise AuthenticationError("Invalid token")


async def get_current_user_id(
    claims: dict[str, Any] = Depends(verify_clerk_token),
) -> str:
    """Extract user ID from verified JWT claims."""
    user_id = claims.get("sub")
    if not user_id:
        raise AuthenticationError("Invalid token: missing user ID")
    return user_id


class CredentialEncryption:
    """Encrypt and decrypt credentials using Fernet symmetric encryption."""

    def __init__(self, key: str):
        """
        Initialize with encryption key.

        Args:
            key: 32-byte URL-safe base64-encoded key for Fernet.
        """
        self.fernet = Fernet(key.encode())

    def encrypt(self, data: dict[str, Any]) -> bytes:
        """
        Encrypt credential data.

        Args:
            data: Dictionary of credentials to encrypt.

        Returns:
            Encrypted bytes.
        """
        plaintext = json.dumps(data)
        return self.fernet.encrypt(plaintext.encode())

    def decrypt(self, ciphertext: bytes) -> dict[str, Any]:
        """
        Decrypt credential data.

        Args:
            ciphertext: Encrypted bytes.

        Returns:
            Decrypted credential dictionary.
        """
        plaintext = self.fernet.decrypt(ciphertext).decode()
        return json.loads(plaintext)


def get_credential_encryption(
    settings: Settings = Depends(get_settings),
) -> CredentialEncryption:
    """Get credential encryption instance."""
    return CredentialEncryption(settings.encryption_key)
