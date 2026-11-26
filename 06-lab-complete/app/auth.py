"""API key authentication."""
import hmac
from typing import Optional

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from .config import settings


api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: Optional[str] = Security(api_key_header)) -> str:
    """Reject missing or invalid keys with the same unauthorized response."""
    if not api_key or not settings.agent_api_key or not hmac.compare_digest(
        api_key, settings.agent_api_key
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return api_key
