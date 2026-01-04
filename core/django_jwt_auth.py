"""
Django JWT Authentication for AI-PA.

This module provides Django-based JWT authentication using djangorestframework-simplejwt,
replacing the Supabase authentication dependency.
"""
from typing import Optional, Tuple, TYPE_CHECKING

from django.contrib.auth import get_user_model
from django.conf import settings
from rest_framework import authentication, exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import UntypedToken

if TYPE_CHECKING:
    from ai_assistant.tenancy.models import Tenant

User = get_user_model()


class DjangoJWTAuthentication(JWTAuthentication):
    """
    Django JWT Authentication that extracts tenant_id from token claims.
    
    Extends rest_framework_simplejwt's JWTAuthentication to:
    1. Validate JWT tokens using Django's secret key
    2. Extract tenant_id from token claims
    3. Set request.tenant_id for tenant middleware
    """
    
    def authenticate(self, request):
        """
        Authenticate the request and return a two-tuple of (user, token).
        """
        header = self.get_header(request)
        if header is None:
            return None

        raw_token = self.get_raw_token(header)
        if raw_token is None:
            return None

        validated_token = self.get_validated_token(raw_token)
        user = self.get_user(validated_token)
        
        # Extract tenant_id from token claims and set on request
        tenant_id = self._extract_tenant_id(validated_token)
        if tenant_id:
            request.tenant_id = tenant_id
            # Also set on user object for compatibility
            if hasattr(user, 'tenant_id'):
                user.tenant_id = tenant_id
        
        return (user, validated_token)
    
    def _extract_tenant_id(self, token) -> Optional[str]:
        """
        Extract tenant_id from JWT token claims.
        
        Looks for tenant_id in:
        1. token['tenant_id'] (direct claim)
        2. token['user_metadata']['tenant_id'] (nested in user_metadata)
        """
        if not token:
            return None
        
        # Try direct claim first
        tenant_id = token.get('tenant_id')
        if tenant_id:
            return str(tenant_id)
        
        # Try nested in user_metadata (for compatibility)
        user_metadata = token.get('user_metadata', {})
        if isinstance(user_metadata, dict):
            tenant_id = user_metadata.get('tenant_id')
            if tenant_id:
                return str(tenant_id)
        
        return None


class DualAuthentication(authentication.BaseAuthentication):
    """
    Dual authentication that supports both Supabase and Django JWT tokens.
    
    This allows gradual migration from Supabase to Django auth:
    1. Try Django JWT authentication first (new method)
    2. Fall back to Supabase JWT authentication (legacy method)
    
    This ensures backward compatibility during migration.
    """
    
    def __init__(self):
        self.django_auth = DjangoJWTAuthentication()
        # Import Supabase auth lazily to avoid errors if Supabase is removed
        try:
            from core.authentication import SupabaseJWTAuthentication
            self.supabase_auth = SupabaseJWTAuthentication()
        except (ImportError, AttributeError):
            self.supabase_auth = None
    
    def authenticate(self, request):
        """
        Try Django auth first, then fall back to Supabase auth.
        """
        # Try Django JWT authentication first
        try:
            result = self.django_auth.authenticate(request)
            if result:
                user, token = result
                return (user, token)
        except (InvalidToken, TokenError):
            # Django token invalid, try Supabase
            pass
        except Exception as e:
            # Log but don't fail - try Supabase fallback
            import logging
            logger = logging.getLogger(__name__)
            logger.debug(f"Django auth failed: {e}, trying Supabase fallback")
        
        # Fall back to Supabase authentication (if available)
        if self.supabase_auth:
            try:
                result = self.supabase_auth.authenticate(request)
                if result:
                    return result
            except Exception as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.debug(f"Supabase auth failed: {e}")
        
        # No authentication succeeded
        return None

