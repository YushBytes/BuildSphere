"""
Minimal API-key authentication for the ML service.

This is deliberately not a full auth/RBAC system — Phase 1 owns that.
Here we only need to stop anonymous/public traffic from hitting an
unauthenticated LLM-backed API.
"""
import hmac
import logging

from fastapi import Header, HTTPException, status

from src.config import get_settings

logger = logging.getLogger("buildsphere.auth")


def require_api_key(x_api_key: str = Header(default="")) -> None:
    settings = get_settings()

    if not settings.api_key:
        logger.error("API_KEY is not configured; refusing all protected requests.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service is not configured for authentication.",
        )

    if not x_api_key or not hmac.compare_digest(x_api_key, settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key.",
        )
