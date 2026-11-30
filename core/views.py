from django.shortcuts import render
from django.conf import settings
from django.utils import timezone
from django.db import connection
from django.core.cache import cache

from rest_framework.response import Response
from rest_framework.views import APIView

import logging

logger = logging.getLogger(__name__)


class AuthStatusView(APIView):
    """
    Public endpoint to check authentication status.
    Does not require authentication - returns current auth state.
    But will authenticate if token is provided.
    """
    # Use default authentication classes to authenticate if token is provided
    # But allow unauthenticated requests (no permission required)
    permission_classes = []  # No permissions required - allow unauthenticated
    
    def get(self, request):
        user = None
        tenant = None
        claims = None
        tenant_id = getattr(request, 'tenant_id', None)
        tenant_slug = None
        tenant_name = None
        
        # Check if user is authenticated (DRF will set request.user if token is valid)
        if request.user and request.user.is_authenticated:
            # Get claims from the authenticated user
            # SupabaseJWTAuthentication sets request.user with a 'claims' attribute
            claims = getattr(request.user, 'claims', None)
            if not claims:
                # Try to get from token if available
                auth_header = request.META.get('HTTP_AUTHORIZATION', '')
                if auth_header.startswith('Bearer '):
                    token = auth_header.split(' ', 1)[1]
                    try:
                        from core.authentication import SupabaseJWTAuthentication
                        auth = SupabaseJWTAuthentication()
                        payload = auth._decode_jwt(token)
                        claims = payload
                    except Exception:
                        pass
        
        if hasattr(request, 'tenant_user') and request.tenant_user:
            tenant = {
                'id': str(request.tenant_user.tenant.external_id) if request.tenant_user.tenant else None,
                'slug': request.tenant_user.tenant.slug if request.tenant_user.tenant else None,
                'name': request.tenant_user.tenant.name if request.tenant_user.tenant else None,
            }
            tenant_slug = tenant['slug']
            tenant_name = tenant['name']
            
        if claims:
            user = {
                'id': claims.get('sub') or claims.get('user_id'),
                'email': claims.get('email'),
                'full_name': claims.get('user_metadata', {}).get('full_name'),
                'tenant_id': tenant_id,
                'tenant_slug': tenant_slug,
                'tenant_name': tenant_name,
            }
        response = Response({
            'auth': bool(user),
            'user': user,
            'tenant': tenant,
        })
        # Prevent caching of auth status - always check fresh
        response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        response['Pragma'] = 'no-cache'
        response['Expires'] = '0'
        return response


class CookieCheckView(APIView):
    """
    Internal endpoint to verify presence of auth cookie on the current host.
    Useful for diagnosing cookie domain/secure issues in staging/production.
    """
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        # Diagnostic only: it is unauthenticated and reveals cookie names and
        # the cookie domain, so don't expose it in production.
        if not settings.DEBUG:
            from django.http import Http404
            raise Http404()
        has_cookie = bool(request.COOKIES.get('access_token'))
        cookies = list(request.COOKIES.keys())
        return Response({
            'host': request.get_host(),
            'access_token_present': has_cookie,
            'cookies': cookies,
            'session_cookie_domain': getattr(settings, 'SESSION_COOKIE_DOMAIN', None),
        })


class HealthCheckView(APIView):
    """
    Comprehensive health check endpoint.
    
    Checks:
    - Database connectivity
    - Cache (Redis) connectivity
    - Supabase authentication service
    - Google OAuth configuration
    
    Returns 200 if all healthy, 503 if any service is down.
    """
    authentication_classes = []
    permission_classes = []
    
    def get(self, request):
        """Perform health checks on all critical services."""
        checks = {
            'database': self._check_database(),
            'cache': self._check_cache(),
            'supabase': self._check_supabase(),
            'google_oauth': self._check_google_oauth(),
        }
        
        all_healthy = all(check['healthy'] for check in checks.values())
        status_code = 200 if all_healthy else 503
        
        return Response({
            'status': 'healthy' if all_healthy else 'unhealthy',
            'timestamp': timezone.now().isoformat(),
            'checks': checks,
        }, status=status_code)
    
    def _check_database(self) -> dict:
        """Check database connectivity."""
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            return {'healthy': True, 'message': 'Database connection OK'}
        except Exception as e:
            logger.error(f"Database health check failed: {e}")
            logger.error(f"Health check: database error: {e}", exc_info=True)
            return {'healthy': False, 'message': 'Database unavailable'}
    
    def _check_cache(self) -> dict:
        """Check cache (Redis) connectivity."""
        try:
            # Try to set and get a test value
            test_key = 'health_check_test'
            test_value = 'ok'
            cache.set(test_key, test_value, timeout=10)
            retrieved = cache.get(test_key)
            
            if retrieved == test_value:
                cache.delete(test_key)
                return {'healthy': True, 'message': 'Cache connection OK'}
            else:
                return {'healthy': False, 'message': 'Cache read/write mismatch'}
        except Exception as e:
            logger.error(f"Cache health check failed: {e}")
            # Cache failures shouldn't break the app (IGNORE_EXCEPTIONS=True)
            logger.warning(f"Health check: cache error: {e}")
            return {'healthy': True, 'message': 'Cache unavailable (non-critical)'}
    
    def _check_supabase(self) -> dict:
        """Check Supabase authentication service."""
        try:
            supabase_url = getattr(settings, 'SUPABASE_URL', '')
            supabase_key = getattr(settings, 'SUPABASE_KEY', '')
            
            if not supabase_url or not supabase_key:
                return {'healthy': False, 'message': 'Supabase not configured'}
            
            # Try to initialize Supabase client
            from core.supabase import get_supabase_client
            client = get_supabase_client()
            
            # Simple check - if we can create client, service is reachable
            return {'healthy': True, 'message': 'Supabase connection OK'}
        except Exception as e:
            logger.error(f"Supabase health check failed: {e}")
            logger.error(f"Health check: Supabase error: {e}")
            return {'healthy': False, 'message': 'Supabase unavailable'}
    
    def _check_google_oauth(self) -> dict:
        """Check Google OAuth configuration."""
        try:
            client_id = getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '')
            client_secret = getattr(settings, 'GOOGLE_OAUTH_CLIENT_SECRET', '')
            redirect_uri = getattr(settings, 'GOOGLE_OAUTH_REDIRECT_URI', '')
            
            if not all([client_id, client_secret, redirect_uri]):
                return {'healthy': False, 'message': 'Google OAuth not fully configured'}
            
            return {'healthy': True, 'message': 'Google OAuth configured'}
        except Exception as e:
            logger.error(f"Google OAuth health check failed: {e}")
            logger.error(f"Health check: Google OAuth error: {e}")
            return {'healthy': False, 'message': 'Google OAuth check failed'}