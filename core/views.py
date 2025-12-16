from django.shortcuts import render

from rest_framework.response import Response
from rest_framework.views import APIView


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