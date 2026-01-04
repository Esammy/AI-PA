"""
Mixins for tenant-based authentication and authorization.
"""
from typing import Optional
import uuid
from django.http import HttpResponseRedirect, HttpResponseForbidden
from django.urls import reverse
from django.contrib.auth import logout
import logging

from .models import Tenant, TenantUser

logger = logging.getLogger(__name__)


class TenantOwnerRequiredMixin:
    """
    Mixin for class-based views that require the user to own the tenant.
    
    Checks:
    1. User is authenticated (via Supabase JWT or session)
    2. User belongs to the tenant (via TenantUser relationship)
    3. User has appropriate role (owner/admin by default)
    
    Usage:
        class MyView(TenantOwnerRequiredMixin, APIView):
            required_role = TenantUser.ROLE_OWNER  # or ROLE_ADMIN
    """
    
    # Roles that are allowed (default: owner and admin)
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def dispatch(self, request, *args, **kwargs):
        """Check authentication and tenant ownership before processing request."""
        # Get tenant from request (set by middleware)
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            return self._handle_no_tenant(request)
        
        # For APIView, authentication happens in initial() which is called by dispatch()
        # So we need to call super().dispatch() first, then check in initial()
        # But we can't do that because we need early returns...
        # Instead, let's check if this is an APIView and handle differently
        from rest_framework.views import APIView
        if isinstance(self, APIView):
            # For APIView, we'll do checks in initial() after authentication
            # Just call super to let DRF handle authentication
            return super().dispatch(request, *args, **kwargs)
        else:
            # For TemplateView or other views, check here
            return self._check_and_dispatch(request, *args, **kwargs)
    
    def initial(self, request, *args, **kwargs):
        """
        Override DRF's initial() to check authentication and authorization.
        This is called AFTER authentication but BEFORE the actual handler method.
        """
        # Call parent initial() first (this performs authentication)
        if hasattr(super(), 'initial'):
            super().initial(request, *args, **kwargs)
        
        # Now check authentication and authorization
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            from rest_framework.exceptions import NotFound
            raise NotFound('Tenant not found')
        
        user = getattr(request, 'user', None)
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        
        # Log for debugging
        logger.debug(f"BossChatView initial() - user: {user}, is_authenticated: {getattr(user, 'is_authenticated', False) if user else False}, has_auth_header: {bool(auth_header)}, tenant: {tenant.slug if tenant else None}")
        
        if not user or not getattr(user, 'is_authenticated', False):
            # Check if there's an Authorization header but authentication failed
            if auth_header:
                logger.warning(f"Authentication header present but user not authenticated. Header: {auth_header[:20]}...")
            from rest_framework.exceptions import AuthenticationFailed
            raise AuthenticationFailed('Authentication required. Please provide a valid JWT token in the Authorization header.')
        
        # Check tenant ownership
        tenant_user = self._get_tenant_user(user, tenant)
        if not tenant_user:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('You do not have access to this tenant')
        
        # Check role
        if tenant_user.role not in self.allowed_roles:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f'Insufficient permissions. Required role: {self.allowed_roles}. Your role: {tenant_user.role}'
            )
        
        # All checks passed
        request.tenant_user = tenant_user
    
    def _check_and_dispatch(self, request, *args, **kwargs):
        """Check authentication for non-APIView classes."""
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            return self._handle_no_tenant(request)
        
        # For non-APIView, check user from request
        user = getattr(request, 'user', None)
        if not user or not getattr(user, 'is_authenticated', False):
            return self._handle_not_authenticated(request)
        
        # Check tenant ownership
        tenant_user = self._get_tenant_user(user, tenant)
        if not tenant_user:
            return self._handle_not_authorized(request, tenant)
        
        # Check role
        if tenant_user.role not in self.allowed_roles:
            return self._handle_insufficient_permissions(request, tenant_user)
        
        # All checks passed
        request.tenant_user = tenant_user
        return super().dispatch(request, *args, **kwargs)
    
    def _get_tenant_user(self, user, tenant: Tenant) -> Optional[TenantUser]:
        """Get TenantUser record linking user to tenant."""
        try:
            # For Django User model (new authentication method)
            if hasattr(user, 'id') and not hasattr(user, 'claims'):
                # This is a Django User object
                return TenantUser.objects.filter(
                    tenant=tenant,
                    user=user,  # Use user ForeignKey
                    is_active=True
                ).first()
            
            # For SupabaseUser (legacy), extract auth_user_id from claims
            if hasattr(user, 'claims'):
                auth_user_id = user.claims.get('sub') or user.claims.get('id')
                if auth_user_id:
                    try:
                        auth_user_uuid = uuid.UUID(str(auth_user_id))
                        return TenantUser.objects.filter(
                            tenant=tenant,
                            auth_user_id=auth_user_uuid,  # Use auth_user_id for Supabase users
                            is_active=True
                        ).first()
                    except (ValueError, TypeError):
                        pass
            
            # Fallback: For Django User model, check by email (backward compatibility)
            if hasattr(user, 'email'):
                return TenantUser.objects.filter(
                    tenant=tenant,
                    email=user.email,
                    is_active=True
                ).first()
        except Exception as e:
            logger.error(f"Error checking tenant user: {e}", exc_info=True)
        
        return None
    
    def _handle_no_tenant(self, request):
        """Handle case where tenant is not found."""
        if self._is_api_request(request):
            # For APIView, we need to raise an exception instead of returning Response directly
            from rest_framework.exceptions import NotFound
            raise NotFound('Tenant not found')
        from django.http import Http404
        raise Http404("Tenant not found")
    
    def _handle_not_authenticated(self, request):
        """Handle case where user is not authenticated."""
        if self._is_api_request(request):
            # For APIView, we need to raise an exception instead of returning Response directly
            from rest_framework.exceptions import AuthenticationFailed
            raise AuthenticationFailed('Authentication required')
        
        # For web requests, redirect to login
        login_url = self._get_login_url(request)
        return HttpResponseRedirect(login_url)
    
    def _handle_not_authorized(self, request, tenant: Tenant):
        """Handle case where user doesn't belong to tenant."""
        if self._is_api_request(request):
            # For APIView, we need to raise an exception instead of returning Response directly
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('You do not have access to this tenant')
        
        # For web requests, show 403 or redirect
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden("You do not have access to this tenant.")
    
    def _handle_insufficient_permissions(self, request, tenant_user: TenantUser):
        """Handle case where user doesn't have required role."""
        if self._is_api_request(request):
            # For APIView, we need to raise an exception instead of returning Response directly
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f'Insufficient permissions. Required role: {self.allowed_roles}. Your role: {tenant_user.role}'
            )
        
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden(
            f"Insufficient permissions. Your role: {tenant_user.role}"
        )
    
    def _is_api_request(self, request) -> bool:
        """Check if this is an API request (JSON expected)."""
        content_type = request.content_type or ''
        return (
            'application/json' in content_type or
            request.path.startswith('/api/') or
            request.META.get('HTTP_ACCEPT', '').startswith('application/json')
        )
    
    def _get_login_url(self, request) -> str:
        """Get login URL, preserving current path for redirect after login."""
        # Use /login/ path (works on both main site and tenant subdomains)
        login_path = '/login/'
        
        # Preserve current path for redirect after login
        current_path = request.get_full_path()
        if current_path and current_path != login_path:
            from urllib.parse import quote
            login_path += f'?next={quote(current_path)}'
        
        return login_path


class TenantMemberRequiredMixin(TenantOwnerRequiredMixin):
    """
    Mixin that allows owner, admin, and member roles.
    """
    allowed_roles = [
        TenantUser.ROLE_OWNER,
        TenantUser.ROLE_ADMIN,
        TenantUser.ROLE_MEMBER,
    ]

