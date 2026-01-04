"""
Utility functions for OAuth and service connections.
"""
from __future__ import annotations

import logging
from urllib.parse import urlparse

from django.conf import settings

from .oauth_state import OAuthStateManager

logger = logging.getLogger(__name__)


def sign_oauth_state(data: dict) -> str:
    """
    Sign OAuth state parameter with HMAC to prevent tampering.
    
    Uses OAuthStateManager for secure state handling.
    
    Args:
        data: Dictionary containing state data (e.g., tenant_id, redirect_url)
    
    Returns:
        Secure base64-encoded state string with HMAC signature
    """
    tenant_id = data.get('tenant_id', '')
    redirect_url = data.get('redirect_url', '')
    service_type = data.get('service_type', 'google_calendar')
    user_id = data.get('user_id')
    
    try:
        state = OAuthStateManager.create_state(
            tenant_id=tenant_id,
            redirect_url=redirect_url,
            service_type=service_type,
            user_id=user_id,
        )
        logger.debug(f"Created OAuth state for tenant: {tenant_id}")
        return state
    except ValueError as e:
        logger.error(f"Failed to create OAuth state: {e}")
        raise


def verify_oauth_state(state: str) -> dict | None:
    """
    Verify and parse OAuth state parameter.
    
    Uses OAuthStateManager for secure verification.
    
    Args:
        state: Signed state string from OAuth callback
    
    Returns:
        Dictionary with state data if valid, None if invalid/tampered
    """
    if not state:
        logger.warning("Empty state parameter")
        return None
    
    try:
        payload = OAuthStateManager.verify_state(state)
        logger.debug(f"Verified OAuth state for tenant: {payload.get('tenant_id')}")
        return payload
    except ValueError as e:
        logger.warning(f"State verification failed: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error verifying OAuth state: {e}", exc_info=True)
        return None


def validate_redirect_url(url: str) -> bool:
    """
    Validate redirect URL is in whitelist.
    
    Args:
        url: Redirect URL to validate
    
    Returns:
        True if URL is valid (empty is OK), False otherwise
    """
    if not url:
        return True  # Empty redirect URL is allowed
    
    # Get whitelist from settings
    allowed_urls = getattr(settings, 'OAUTH_REDIRECT_URL_WHITELIST', [])
    
    if not allowed_urls:
        # If no whitelist configured, allow all (for development)
        logger.warning("No OAuth redirect URL whitelist configured - allowing all URLs")
        return True
    
    try:
        target = urlparse(url)
    except Exception:
        logger.warning(f"Invalid redirect URL format: {url}")
        return False

    for allowed in allowed_urls:
        try:
            ref = urlparse(allowed)
        except Exception:
            # Skip malformed entries
            continue
        if not ref.scheme or not ref.netloc:
            # Treat bare host entries as netloc-only matches
            if target.netloc == allowed:
                return True
            continue
        # Require exact scheme+netloc match
        if target.scheme == ref.scheme and target.netloc == ref.netloc:
            # Path prefix match (ref.path can be empty or '/prefix')
            if not ref.path or target.path.startswith(ref.path.rstrip('/')):
                return True
    
    logger.warning(f"Redirect URL not in whitelist: {url}")
    return False

