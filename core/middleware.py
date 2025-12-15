"""
Middleware for authenticating web requests using JWT tokens from cookies.
"""
import logging
from django.utils.deprecation import MiddlewareMixin

from core.authentication import SupabaseJWTAuthentication

logger = logging.getLogger(__name__)


class WebAuthenticationMiddleware(MiddlewareMixin):
    """
    Middleware that authenticates web requests (TemplateView) using JWT tokens from cookies.
    
    This allows TemplateView pages to access request.user just like APIView pages.
    The token can be in:
    1. Cookie: 'access_token'
    2. Query parameter: 'token' (for initial redirects after login)
    
    This middleware sets the Authorization header from the cookie so that
    SupabaseJWTAuthentication can authenticate the request.
    
    Security Note: Tokens should only come from cookies (httpOnly preferred) or
    Authorization headers. Query parameters are supported as a fallback for legacy
    redirects but should be cleaned from URLs immediately.
    """
    
    def process_request(self, request):
        """Set Authorization header from cookie/query param for web and API requests."""
        # Skip if Authorization header already exists
        if request.META.get('HTTP_AUTHORIZATION'):
            return None
        
        # Try to get token from cookie first (preferred method)
        token = request.COOKIES.get('access_token')
        
        # If not in cookie, try query parameter (legacy fallback - should be removed)
        # This is a security risk but kept for backward compatibility
        # TODO: Remove query parameter support once all redirects are fixed
        if not token:
            token = request.GET.get('token')
            if token:
                # Log warning about token in URL (security risk)
                logger.warning(f"WebAuthenticationMiddleware: Token found in URL query parameter - this is insecure. URL: {request.path}")
        
        if not token:
            # No token found
            return None
        
        # Set Authorization header so SupabaseJWTAuthentication can use it
        # This works for both web requests (TemplateView) and API requests (APIView)
        request.META['HTTP_AUTHORIZATION'] = f'Bearer {token}'
        
        # For API requests, we let DRF handle authentication in the view
        # For web requests (TemplateView), authenticate here
        is_api_request = request.path.startswith('/api/')
        
        if not is_api_request:
            # For web requests, authenticate here so request.user is available
            try:
                auth = SupabaseJWTAuthentication()
                result = auth.authenticate(request)
                
                if result:
                    user, token_payload = result
                    request.user = user
                    # Also set tenant_id if available
                    if hasattr(user, 'tenant_id'):
                        request.tenant_id = user.tenant_id
                    # tenant_user should be set by SupabaseJWTAuthentication
                    # but let's make sure it's available
                    if hasattr(request, 'tenant_user'):
                        logger.debug(f"WebAuthenticationMiddleware: Authenticated user from cookie/query param with tenant_user")
                    else:
                        logger.debug(f"WebAuthenticationMiddleware: Authenticated user from cookie/query param")
                else:
                    # Token invalid or expired
                    logger.debug(f"WebAuthenticationMiddleware: Token found but authentication failed")
                    # Don't set request.user, let it remain None
                    
            except Exception as e:
                # Log the error but don't break the request
                # This allows the page to load even if token is invalid
                logger.debug(f"WebAuthenticationMiddleware: Error authenticating: {e}")
                # Don't break the request, just leave user unauthenticated
        else:
            # For API requests, just set the header - DRF will handle authentication
            logger.debug(f"WebAuthenticationMiddleware: Set Authorization header for API request: {request.path}")
        
        return None

