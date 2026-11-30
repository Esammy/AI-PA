"""Tenant middleware for enforcing tenant isolation."""
from __future__ import annotations

import logging
from typing import Optional

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, HttpResponseNotFound

from .models import Tenant, TenantUser

logger = logging.getLogger(__name__)


class SubdomainTenantMiddleware:
    """
    Resolve tenant based on request subdomain.

    This middleware enables URLs like https://tenant.yourplatform.com to automatically
    attach the tenant context to the request. It runs before the Supabase JWT tenant
    resolver so that both public (unauthenticated) and authenticated flows work.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.platform_domain = getattr(settings, 'PLATFORM_DOMAIN', '').lstrip('.').lower()
        self.main_site_domain = getattr(settings, 'MAIN_SITE_DOMAIN', '').lstrip('.').lower()
        self.reserved_subdomains = set(getattr(settings, 'RESERVED_SUBDOMAINS', []))
        self.main_hosts = {
            self.platform_domain,
            self.main_site_domain,
            'localhost',
            '127.0.0.1',
        }
        self.main_hosts.update(getattr(settings, 'MAIN_SITE_ADDITIONAL_HOSTS', []))
        self.main_hosts = {host for host in self.main_hosts if host}
        dev_hosts = getattr(settings, 'SUBDOMAIN_DEV_HOSTS', ['localhost'])
        self.subdomain_suffixes = []
        if self.platform_domain and self.platform_domain not in {'localhost', '127.0.0.1'}:
            self.subdomain_suffixes.append(f".{self.platform_domain}")
        for dev_host in dev_hosts:
            dev_host = dev_host.lstrip('.')
            if dev_host:
                self.subdomain_suffixes.append(f".{dev_host}")

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if getattr(request, "tenant", None):
            return self.get_response(request)

        host = self._extract_host(request)
        subdomain = None
        
        # First, try to extract subdomain from hostname
        if host and host not in self.main_hosts:
            subdomain = self._extract_subdomain(host)
            if subdomain and subdomain not in self.reserved_subdomains:
                tenant = self._get_tenant(subdomain)
                if tenant:
                    request.tenant = tenant
                    request.tenant_id = getattr(tenant, "external_id", str(tenant.id))
                    request.subdomain = subdomain
                    request.tenant_from_subdomain = True
                    logger.debug(f"SubdomainTenantMiddleware: Resolved tenant from hostname: {host} -> {subdomain} -> {tenant.slug}")
                    return self.get_response(request)
        
        # Fallback: Check X-Tenant-Subdomain header (for API requests from subdomain frontend)
        # This is critical for frontend requests that go through Next.js proxy
        tenant_subdomain = request.META.get('HTTP_X_TENANT_SUBDOMAIN')
        if tenant_subdomain:
            # Clean the header value (remove whitespace, convert to lowercase)
            tenant_subdomain = tenant_subdomain.strip().lower()
            if tenant_subdomain and tenant_subdomain not in self.reserved_subdomains:
                logger.debug(f"SubdomainTenantMiddleware: Checking X-Tenant-Subdomain header: '{tenant_subdomain}' for path: {request.path}")
                tenant = self._get_tenant(tenant_subdomain)
                if tenant:
                    request.tenant = tenant
                    request.tenant_id = getattr(tenant, "external_id", str(tenant.id))
                    request.subdomain = tenant_subdomain
                    request.tenant_from_subdomain = True
                    logger.info(f"SubdomainTenantMiddleware: Resolved tenant from X-Tenant-Subdomain header: '{tenant_subdomain}' -> {tenant.slug} for path: {request.path}")
                    return self.get_response(request)
                else:
                    logger.warning(f"SubdomainTenantMiddleware: Tenant lookup failed for X-Tenant-Subdomain header: '{tenant_subdomain}' (path: {request.path})")
            else:
                logger.debug(f"SubdomainTenantMiddleware: X-Tenant-Subdomain header '{tenant_subdomain}' is reserved or empty")
        else:
            # Log when header is missing for API requests (helps debug)
            if request.path.startswith('/api/'):
                logger.debug(f"SubdomainTenantMiddleware: No X-Tenant-Subdomain header for API path: {request.path}, host: {host}")
        
        # If we tried to get a tenant but failed, handle missing tenant
        if subdomain:
            return self._handle_missing_tenant(request, host, subdomain)
        
        return self.get_response(request)

    def _extract_host(self, request: HttpRequest) -> str:
        try:
            host = request.get_host()
        except Exception:
            return ""
        # Remove port if present
        if ":" in host:
            host = host.split(":", 1)[0]
        return host.lower()

    def _extract_subdomain(self, host: str) -> Optional[str]:
        for suffix in self.subdomain_suffixes:
            if host.endswith(suffix):
                candidate = host[: -len(suffix)]
                if candidate.endswith('.'):
                    candidate = candidate[:-1]
                return candidate or None
        return None

    def _get_tenant(self, slug: str) -> Optional[Tenant]:
        try:
            tenant = Tenant.objects.get(slug=slug, is_active=True)
            logger.debug(f"SubdomainTenantMiddleware: Found tenant {tenant.slug} (id={tenant.id})")
            return tenant
        except Tenant.DoesNotExist:
            logger.warning(f"SubdomainTenantMiddleware: Tenant not found or inactive for slug: {slug}")
            return None

    def _handle_missing_tenant(self, request: HttpRequest, host: str, slug: str) -> HttpResponse:
        logger.warning("Subdomain tenant not found for host=%s slug=%s", host, slug)
        return HttpResponseNotFound("Booking page not found.")


class TenantMiddleware:
    """
    Resolves the tenant object for authenticated API requests.

    Authentication layer sets ``request.tenant_id`` from the Supabase JWT.
    This middleware loads the corresponding ``Tenant`` instance, ensures the
    tenant is active, and exposes it via ``request.tenant``. 
    
    IMPORTANT: Only resolves tenant when:
    1. We're on a tenant subdomain (tenant_from_subdomain is True), OR
    2. We're accessing a route that requires a tenant (e.g., /app/*)
    
    For public pages on the main domain (landing page, login, signup), 
    authenticated users can view them without requiring tenant resolution.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        # Routes that require tenant resolution (even on main domain)
        self.tenant_required_paths = [
            '/app/',
            '/api/v1/agents/',
            '/api/v1/tenancy/',
            '/api/v1/services/',
            '/api/v1/tasks/',
            '/api/v1/notifications/',
            '/api/chat/',
        ]

    def __call__(self, request: HttpRequest) -> HttpResponse:
        try:
            request.tenant = self._get_tenant(request)
            if request.tenant:
                logger.debug(f"TenantMiddleware: Resolved tenant {request.tenant.slug} for path {request.path}")
            else:
                logger.debug(f"TenantMiddleware: No tenant resolved for path {request.path}")
                # For API requests, don't raise error - let the view handle tenant resolution after authentication
                # The view's initial() method will resolve tenant after DRF authentication completes
                if request.path.startswith('/api/'):
                    # API views handle tenant resolution themselves after authentication
                    pass
        except PermissionDenied as e:
            # For API requests, don't raise PermissionDenied in middleware
            # Let the view handle it after authentication
            if request.path.startswith('/api/'):
                logger.debug(f"TenantMiddleware: PermissionDenied for API path {request.path}, letting view handle: {e}")
                request.tenant = None
            else:
                # For non-API requests, re-raise PermissionDenied
                logger.warning(f"TenantMiddleware: PermissionDenied for path {request.path}: {e}")
                raise
        except Exception as e:
            # Log any other exceptions but don't break the request
            logger.error(f"Error in TenantMiddleware: {e}", exc_info=True)
            request.tenant = None
        return self.get_response(request)

    def _should_resolve_tenant(self, request: HttpRequest) -> bool:
        """
        Determine if we should attempt to resolve a tenant for this request.
        
        Returns True if:
        1. We're on a tenant subdomain (tenant_from_subdomain is True), OR
        2. The path requires a tenant (e.g., /app/* routes)
        """
        # If tenant already set by SubdomainTenantMiddleware, we should use it
        if getattr(request, "tenant_from_subdomain", False):
            return True
        
        # Check if path requires tenant
        path = request.path
        for required_path in self.tenant_required_paths:
            if path.startswith(required_path):
                return True
        
        # For all other paths on main domain, don't require tenant
        return False

    def _get_tenant(self, request: HttpRequest) -> Optional[Tenant]:
        """
        Resolve tenant with clear priority order:
        1. Subdomain (set by SubdomainTenantMiddleware)
        2. X-Tenant-Subdomain header (for API requests)
        3. Query parameter (tenant or tenant_id) - for development/testing
        4. JWT tenant_id (from authentication)
        5. TenantUser lookup (fallback for sync issues)
        
        Returns None for public pages that don't require tenant.
        """
        # Only resolve tenant if we should (on subdomain or tenant-required route)
        if not self._should_resolve_tenant(request):
            return None
        
        # Priority 1: Subdomain (already resolved by SubdomainTenantMiddleware)
        if getattr(request, "tenant", None):
            return request.tenant
        
        # Priority 2: X-Tenant-Subdomain header (for API requests from subdomain frontend)
        tenant_subdomain = request.META.get('HTTP_X_TENANT_SUBDOMAIN')
        if tenant_subdomain:
            tenant = self._get_tenant_by_slug(tenant_subdomain)
            if tenant:
                request.tenant = tenant
                request.tenant_id = tenant.external_id
                request.subdomain = tenant_subdomain
                return tenant
        
        # Priority 3: Query parameter (for development/testing with Postman, etc.)
        # Only allow in DEBUG mode. (request.user is always set by
        # AuthenticationMiddleware - AnonymousUser is truthy - so it must not
        # be used as a gate here.)
        from django.conf import settings
        if settings.DEBUG:
            tenant_slug = request.GET.get('tenant')
            if tenant_slug:
                tenant = self._get_tenant_by_slug(tenant_slug)
                if tenant:
                    request.tenant = tenant
                    request.tenant_id = tenant.external_id
                    request.subdomain = tenant_slug
                    logger.debug(f"TenantMiddleware: Resolved tenant from query parameter 'tenant': {tenant_slug}")
                    return tenant
            
            tenant_id = request.GET.get('tenant_id')
            if tenant_id:
                tenant = self._get_tenant_by_external_id(tenant_id)
                if tenant:
                    request.tenant = tenant
                    request.tenant_id = tenant.external_id
                    logger.debug(f"TenantMiddleware: Resolved tenant from query parameter 'tenant_id': {tenant_id}")
                    return tenant
        
        # Priority 4: JWT tenant_id (from authentication)
        # Note: This might not be set yet if middleware runs before DRF authentication
        # But WebAuthenticationMiddleware might have set it for web requests
        tenant_external_id = getattr(request, "tenant_id", None)
        if tenant_external_id:
            tenant = self._get_tenant_by_external_id(tenant_external_id)
            if tenant:
                self._link_tenant_to_user(request, tenant)
                return tenant
        
        # Priority 5: TenantUser lookup (fallback for sync issues)
        # This works even if authentication hasn't completed yet
        user = getattr(request, "user", None)
        if user:
            # Skip if user is AnonymousUser (not authenticated)
            if not getattr(user, 'is_authenticated', False):
                return None
            
            # For SupabaseUser (has claims)
            if hasattr(user, 'claims'):
                tenant = self._get_tenant_from_user(user)
                if tenant:
                    logger.info(f"Resolved tenant from TenantUser fallback for user {user.claims.get('sub')}")
                    request.tenant_id = tenant.external_id
                    return tenant
            # For Django User (has id and is not AnonymousUser)
            elif hasattr(user, 'id'):
                try:
                    # Try to get the actual ID value (will fail if AnonymousUser/SimpleLazyObject)
                    user_id = int(user.id) if user.id is not None else None
                    if user_id is None:
                        return None
                    
                    from .models import TenantUser
                    tenant_user = TenantUser.objects.filter(
                        user_id=user_id,  # Use user_id instead of user to avoid SimpleLazyObject issue
                        is_active=True
                    ).select_related('tenant').first()
                    if tenant_user and tenant_user.tenant and tenant_user.tenant.is_active:
                        logger.info(f"Resolved tenant from TenantUser for Django user {user_id}")
                        request.tenant_id = tenant_user.tenant.external_id
                        request.tenant_user = tenant_user
                        return tenant_user.tenant
                except (TypeError, ValueError, AttributeError):
                    # user.id is a SimpleLazyObject (AnonymousUser) or invalid - skip
                    return None
        
        return None
    
    def _get_tenant_by_slug(self, slug: str) -> Optional[Tenant]:
        """Get tenant by slug with error handling."""
        try:
            return Tenant.objects.get(slug=slug, is_active=True)
        except Tenant.DoesNotExist:
            logger.warning(f"Tenant not found for slug: {slug}")
            return None
        except Exception as e:
            logger.error(f"Error resolving tenant by slug {slug}: {e}")
            return None
    
    def _get_tenant_by_external_id(self, external_id: str) -> Optional[Tenant]:
        """Get tenant by external_id with error handling."""
        try:
            tenant = Tenant.objects.by_external_id(external_id).get()
            if not tenant.is_active:
                logger.warning(f"Tenant {external_id} is inactive")
                raise PermissionDenied("Tenant is inactive")
            return tenant
        except Tenant.DoesNotExist:
            logger.warning(f"Tenant not found: {external_id}")
            return None
        except PermissionDenied:
            raise
        except Exception as e:
            logger.error(f"Error looking up tenant {external_id}: {e}", exc_info=True)
            return None
    
    def _link_tenant_to_user(self, request: HttpRequest, tenant: Tenant) -> None:
        """Link tenant to user object for convenience."""
        user = getattr(request, "user", None)
        if user is not None:
            setattr(user, "tenant", tenant)
            setattr(user, "tenant_id", tenant.external_id)
    
    def _get_tenant_from_user(self, user) -> Optional[Tenant]:
        """
        Get tenant from user by querying TenantUser.
        
        This is a fallback when:
        - tenant_id in JWT doesn't match database
        - User authenticated but no tenant_id in JWT
        - Data sync issues between Supabase and PostgreSQL
        
        Resolution order:
        1. Query by auth_user_id (primary method)
        2. Query by email (fallback for sync issues)
        3. Auto-fix sync issues by updating auth_user_id
        """
        try:
            import uuid
            
            # Extract user ID from JWT claims
            user_id = user.claims.get('sub') or user.claims.get('user_id')
            if not user_id:
                logger.debug("No user ID in JWT claims")
                return None
            
            auth_user_id = uuid.UUID(user_id)
            
            # Method 1: Query by auth_user_id (primary)
            tenant_user = TenantUser.objects.filter(
                auth_user_id=auth_user_id,
                is_active=True
            ).select_related('tenant').first()
            
            if tenant_user and tenant_user.tenant and tenant_user.tenant.is_active:
                return tenant_user.tenant
            
            # Method 2: Query by email (fallback for sync issues)
            user_email = user.claims.get('email') or user.claims.get('user_metadata', {}).get('email')
            if not user_email:
                logger.debug("No email in JWT claims for fallback lookup")
                return None
            
            tenant_user = TenantUser.objects.filter(
                email=user_email,
                is_active=True
            ).select_related('tenant').first()
            
            if tenant_user and tenant_user.tenant and tenant_user.tenant.is_active:
                # Only auto-link rows that were never linked to a Supabase
                # identity. Re-linking a row owned by a different auth user
                # would let any account with the same email take it over.
                if tenant_user.auth_user_id and str(tenant_user.auth_user_id) != str(auth_user_id):
                    logger.warning(
                        "Refusing email fallback: TenantUser %s is linked to another auth user",
                        tenant_user.id,
                    )
                    return None
                metadata = user.claims.get('user_metadata', {}) or {}
                if user.claims.get('email_verified') is False or metadata.get('email_verified') is False:
                    logger.warning("Refusing email fallback for unverified email")
                    return None
                # Auto-fix sync issue: link auth_user_id
                if tenant_user.auth_user_id != auth_user_id:
                    try:
                        tenant_user.auth_user_id = auth_user_id
                        tenant_user.save(update_fields=['auth_user_id'])
                        logger.info(
                            f"Auto-fixed sync issue: Updated TenantUser {tenant_user.id} "
                            f"with auth_user_id {auth_user_id}"
                        )
                    except Exception as e:
                        logger.warning(f"Could not auto-fix TenantUser auth_user_id: {e}")
                
                return tenant_user.tenant
            
            logger.debug(f"No TenantUser found for user_id={user_id} or email={user_email}")
            return None
                    
        except ValueError as e:
            logger.debug(f"Invalid UUID in JWT: {e}")
            return None
        except Exception as e:
            logger.warning(f"Error getting tenant from user: {e}", exc_info=True)
            return None
