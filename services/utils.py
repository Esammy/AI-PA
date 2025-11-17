"""
Utility functions for OAuth and service connections.
"""
from __future__ import annotations

import hmac
import hashlib
import logging
import os
import time
import secrets
from urllib.parse import urlencode, parse_qs, urlparse

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def sign_oauth_state(data: dict) -> str:
    """
    Sign OAuth state parameter with HMAC to prevent tampering.
    
    Args:
        data: Dictionary containing state data (e.g., tenant_id, redirect_url)
    
    Returns:
        URL-encoded state string with HMAC signature appended
    """
    # Attach anti-replay parameters
    payload = {
        **data,
        'issued_at': str(int(time.time())),
        'nonce': secrets.token_urlsafe(16),
    }
    # Create URL-encoded state string
    state_str = urlencode(payload)
    
    # Generate HMAC signature using Django's SECRET_KEY
    signature = hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        state_str.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    
    # Append signature to state
    signed_state = f"{state_str}&sig={signature}"
    
    logger.debug(f"Signed OAuth state (length: {len(signed_state)})")
    return signed_state


def verify_oauth_state(state: str) -> dict | None:
    """
    Verify and parse OAuth state parameter.
    
    Args:
        state: Signed state string from OAuth callback (Django should have already URL-decoded it)
    
    Returns:
        Dictionary with state data if valid, None if invalid/tampered
    """
    if not state:
        logger.warning("Empty state parameter")
        return None
    
    try:
        # Django's request.query_params.get() should already decode the parameter
        # But handle case where it might still be encoded (defensive programming)
        from urllib.parse import unquote
        if '%' in state:
            # State is still URL-encoded, decode it
            state = unquote(state)
        
        # Parse state parameters
        # Use keep_blank_values=True to preserve empty strings (e.g., redirect_url='')
        params = parse_qs(state, keep_blank_values=True)
        
        # Extract signature
        if 'sig' not in params or not params['sig']:
            logger.warning("State parameter missing signature")
            return None
        
        signature = params['sig'][0]
        
        # Reconstruct state string without signature
        # CRITICAL: Must preserve the exact parameter order as when we signed it
        # The order when signing is: tenant_id, redirect_url (as defined in views.py)
        # We need to reconstruct in the same order
        from collections import OrderedDict
        state_data = OrderedDict()
        
        # Reconstruct in the same order as sign_oauth_state (tenant_id, redirect_url)
        # This ensures the urlencode output matches exactly
        for key in ['tenant_id', 'redirect_url', 'issued_at', 'nonce']:
            if key in params:
                # Use first value, or empty string if no values
                state_data[key] = params[key][0] if params[key] else ''
        
        # Add any other parameters (excluding sig) that might exist
        # This handles future extensions gracefully
        for key, values in params.items():
            if key not in state_data and key != 'sig':
                state_data[key] = values[0] if values else ''
        
        # Reconstruct the original state string format
        # This should match exactly what was signed
        state_without_sig = urlencode(state_data, doseq=False)
        
        # Generate expected signature
        expected_sig = hmac.new(
            settings.SECRET_KEY.encode('utf-8'),
            state_without_sig.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        # Use constant-time comparison to prevent timing attacks
        if not hmac.compare_digest(signature, expected_sig):
            logger.warning(
                f"State parameter signature verification failed - possible tampering. "
                f"Expected: {expected_sig[:16]}..., Got: {signature[:16]}..."
            )
            logger.debug(f"State string (without sig): {state_without_sig}")
            logger.debug(f"Original state: {state[:100]}...")
            return None
        
        # Anti-replay checks: max-age and single-use nonce
        try:
            max_age = int(getattr(settings, 'OAUTH_STATE_MAX_AGE_SECONDS', 600))
        except Exception:
            max_age = 600
        now = int(time.time())
        try:
            issued_at = int(state_data.get('issued_at', '0'))
        except ValueError:
            issued_at = 0
        if issued_at <= 0 or (now - issued_at) > max_age:
            logger.warning("State parameter expired or invalid issued_at")
            return None
        nonce = state_data.get('nonce', '')
        if not nonce:
            logger.warning("State parameter missing nonce")
            return None
        cache_key = f"oauth_state_nonce:{nonce}"
        # add returns True if key was added, False if it already exists
        if not cache.add(cache_key, '1', timeout=max_age):
            logger.warning("State parameter nonce already used (replay detected)")
            return None

        # Extract and return state data (excluding signature)
        logger.debug(f"Verified OAuth state for tenant_id: {state_data.get('tenant_id', 'unknown')}")
        return dict(state_data)  # Convert OrderedDict to regular dict for return
        
    except Exception as e:
        logger.error(f"Error verifying OAuth state: {e}", exc_info=True)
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

