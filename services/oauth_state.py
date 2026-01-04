"""
OAuth State Management with HMAC validation.

Provides secure state parameter handling for OAuth flows to prevent:
- CSRF attacks
- Open redirect vulnerabilities
- State tampering
"""
import base64
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import Dict, Optional

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)


class OAuthStateManager:
    """
    Secure OAuth state parameter management with HMAC signing.
    
    State parameters are:
    1. Stored in cache with expiration
    2. Signed with HMAC-SHA256 to prevent tampering
    3. One-time use (deleted after verification)
    4. Validated against redirect URL whitelist
    """
    
    CACHE_PREFIX = "oauth_state:"
    
    @classmethod
    def create_state(
        cls,
        tenant_id: str,
        redirect_url: str,
        service_type: str,
        user_id: Optional[str] = None,
    ) -> str:
        """
        Create a cryptographically signed OAuth state parameter.
        
        Args:
            tenant_id: Tenant external ID
            redirect_url: URL to redirect to after OAuth (can be empty for default callback)
            service_type: Type of service (e.g., 'google_calendar')
            user_id: Optional user ID
        
        Returns:
            Base64-encoded state string
        
        Raises:
            ValueError: If redirect URL is provided but not whitelisted
        """
        # Validate redirect URL against whitelist
        cls._validate_redirect_url(redirect_url)
        
        # Create unique state ID
        state_id = str(uuid.uuid4())
        
        # Create payload
        payload = {
            'state_id': state_id,
            'tenant_id': tenant_id,
            'redirect_url': redirect_url,
            'service_type': service_type,
            'user_id': user_id,
            'created_at': timezone.now().isoformat(),
        }
        
        # Store in cache with expiration
        cache_key = f"{cls.CACHE_PREFIX}{state_id}"
        timeout = getattr(settings, 'OAUTH_STATE_MAX_AGE_SECONDS', 600)
        payload_json = json.dumps(payload)
        cache.set(cache_key, payload_json, timeout=timeout)
        
        # Verify it was stored (debug)
        if not cache.get(cache_key):
            logger.error(
                f"Failed to store OAuth state in cache! "
                f"Cache key: {cache_key}. "
                f"Check your CACHES configuration in settings.py"
            )
            raise ValueError("Cache storage failed - check cache configuration")
        
        # Create HMAC signature
        signature = cls._create_signature(payload)
        
        # Create state data with signature
        state_data = {
            'id': state_id,
            'sig': signature,
        }
        
        # Encode as base64
        state_json = json.dumps(state_data, separators=(',', ':'))
        state_encoded = base64.urlsafe_b64encode(state_json.encode()).decode()
        
        logger.info(
            f"Created OAuth state: state_id={state_id}, tenant={tenant_id}, "
            f"service={service_type}, cache_key={cache_key}, expires_in={timeout}s"
        )
        
        return state_encoded
    
    @classmethod
    def verify_state(cls, state: str) -> Dict:
        """
        Verify and retrieve OAuth state data.
        
        Args:
            state: Base64-encoded state string from OAuth callback
        
        Returns:
            Dictionary containing state payload
        
        Raises:
            ValueError: If state is invalid, expired, or tampered with
        """
        if not state:
            raise ValueError("State parameter is required")
        
        try:
            # Decode state
            state_json = base64.urlsafe_b64decode(state).decode()
            state_data = json.loads(state_json)
            
            state_id = state_data.get('id')
            signature = state_data.get('sig')
            
            if not state_id or not signature:
                raise ValueError("Invalid state format")
            
            # Retrieve payload from cache
            cache_key = f"{cls.CACHE_PREFIX}{state_id}"
            payload_json = cache.get(cache_key)
            
            if not payload_json:
                logger.error(
                    f"OAuth state not found in cache. "
                    f"State ID: {state_id}, Cache key: {cache_key}. "
                    f"This could mean: 1) State expired (>10min), "
                    f"2) Cache not configured, or 3) State was already used."
                )
                raise ValueError("State expired or not found")
            
            payload = json.loads(payload_json)
            
            # Verify HMAC signature
            expected_sig = cls._create_signature(payload)
            if not hmac.compare_digest(signature, expected_sig):
                logger.warning(f"State signature mismatch for state_id: {state_id}")
                raise ValueError("State signature invalid - possible tampering")
            
            # Delete state from cache (one-time use)
            cache.delete(cache_key)
            
            logger.info(
                f"Verified OAuth state for tenant {payload.get('tenant_id')}, "
                f"service: {payload.get('service_type')}"
            )
            
            return payload
            
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            logger.error(f"Failed to verify OAuth state: {e}")
            raise ValueError(f"Invalid OAuth state parameter: {str(e)}")
    
    @classmethod
    def _create_signature(cls, payload: Dict) -> str:
        """
        Create HMAC-SHA256 signature for payload.
        
        Args:
            payload: Dictionary to sign
        
        Returns:
            Hex-encoded signature string
        """
        # Sort keys for consistent signature
        message = json.dumps(payload, sort_keys=True).encode()
        
        # Use Django SECRET_KEY as HMAC key
        secret = settings.SECRET_KEY.encode()
        
        # Create HMAC
        signature = hmac.new(secret, message, hashlib.sha256).hexdigest()
        
        return signature
    
    @classmethod
    def _validate_redirect_url(cls, redirect_url: str) -> None:
        """
        Validate redirect URL against whitelist.
        
        Args:
            redirect_url: URL to validate (can be empty/None for default callback)
        
        Raises:
            ValueError: If URL is provided but not whitelisted
        """
        # Allow empty redirect URL (will use default OAuth callback)
        if not redirect_url:
            return
        
        # Get whitelist from settings
        whitelist = getattr(settings, 'OAUTH_REDIRECT_URL_WHITELIST', [])
        
        # Empty whitelist means allow all (dev only - not recommended)
        if not whitelist:
            logger.warning(
                "OAUTH_REDIRECT_URL_WHITELIST is empty - allowing all redirect URLs. "
                "This is insecure! Set whitelist in production."
            )
            return
        
        # Check if URL starts with any whitelisted base URL
        is_whitelisted = any(
            redirect_url.startswith(allowed_url)
            for allowed_url in whitelist
        )
        
        if not is_whitelisted:
            logger.error(
                f"Redirect URL not whitelisted: {redirect_url}. "
                f"Allowed: {whitelist}"
            )
            raise ValueError(
                f"Redirect URL not allowed: {redirect_url}. "
                "The URL must start with one of the whitelisted domains."
            )
    
    @classmethod
    def cleanup_expired_states(cls) -> int:
        """
        Cleanup expired state entries from cache.
        
        This is automatically handled by cache expiration,
        but this method can be called for manual cleanup.
        
        Returns:
            Number of states cleaned up
        """
        # This is a no-op since cache handles expiration automatically
        # Kept for API compatibility and future Redis implementation
        logger.info("State cleanup requested (handled automatically by cache)")
        return 0

