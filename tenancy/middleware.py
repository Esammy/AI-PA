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
                    return self.get_response(request)
        
        # Fallback: Check X-Tenant-Subdomain header (for API requests from subdomain frontend)
        tenant_subdomain = request.META.get('HTTP_X_TENANT_SUBDOMAIN')
        if tenant_subdomain and tenant_subdomain not in self.reserved_subdomains:
            tenant = self._get_tenant(tenant_subdomain)
            if tenant:
                request.tenant = tenant
                request.tenant_id = getattr(tenant, "external_id", str(tenant.id))
                request.subdomain = tenant_subdomain
                request.tenant_from_subdomain = True
                logger.debug(f"SubdomainTenantMiddleware: Resolved tenant from X-Tenant-Subdomain header: {tenant_subdomain}")
                return self.get_response(request)
        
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
            return Tenant.objects.get(slug=slug)
        except Tenant.DoesNotExist:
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
            '/api/chat/',
        ]

    def __call__(self, request: HttpRequest) -> HttpResponse:
        try:
            request.tenant = self._get_tenant(request)
        except PermissionDenied:
            # Re-raise PermissionDenied - these should be handled by DRF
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
        # Only resolve tenant if we should (on subdomain or tenant-required route)
        if not self._should_resolve_tenant(request):
            # On main domain public pages, allow authenticated users without tenant
            return None
        
        # First, check if tenant was already set by SubdomainTenantMiddleware
        if getattr(request, "tenant", None):
            return request.tenant
        
        # Try to get tenant from X-Tenant-Subdomain header (for API requests from subdomain frontend)
        tenant_subdomain = request.META.get('HTTP_X_TENANT_SUBDOMAIN')
        if tenant_subdomain:
            try:
                tenant = Tenant.objects.get(slug=tenant_subdomain, is_active=True)
                request.tenant = tenant
                request.tenant_id = getattr(tenant, "external_id", str(tenant.id))
                request.subdomain = tenant_subdomain
                logger.debug(f"TenantMiddleware: Resolved tenant from X-Tenant-Subdomain header: {tenant_subdomain}")
                return tenant
            except Tenant.DoesNotExist:
                logger.warning(f"TenantMiddleware: Tenant not found for subdomain from header: {tenant_subdomain}")
            except Exception as e:
                logger.error(f"TenantMiddleware: Error resolving tenant from header {tenant_subdomain}: {e}")
        
        tenant_external_id = getattr(request, "tenant_id", None)
        if not tenant_external_id:
            # If no tenant_id but we have a user, try to get tenant from tenant_user
            user = getattr(request, "user", None)
            if user and hasattr(user, 'claims'):
                # Try to get tenant_user from auth_user_id
                tenant = self._get_tenant_from_user(user)
                if tenant:
                    return tenant
            return None

        try:
            tenant = Tenant.objects.by_external_id(tenant_external_id).get()
        except Tenant.DoesNotExist as exc:
            logger.warning(f"Tenant not found: {tenant_external_id}")
            # If tenant_id from JWT doesn't match, try to get tenant from user
            user = getattr(request, "user", None)
            if user and hasattr(user, 'claims'):
                tenant = self._get_tenant_from_user(user)
                if tenant:
                    logger.info(f"Using tenant from user instead of JWT tenant_id {tenant_external_id}")
                    return tenant
            raise PermissionDenied("Tenant not registered") from exc
        except Exception as e:
            logger.error(f"Error looking up tenant {tenant_external_id}: {e}", exc_info=True)
            raise PermissionDenied("Error resolving tenant") from e

        if not tenant.is_active:
            logger.warning(f"Tenant {tenant_external_id} is inactive")
            raise PermissionDenied("Tenant is inactive")

        # Link tenant to user object if available
        user = getattr(request, "user", None)
        if user is not None:
            if hasattr(user, "tenant_id"):
                setattr(user, "tenant", tenant)
            # Also set tenant_id on user if not already set
            if not hasattr(user, "tenant_id") or user.tenant_id != tenant_external_id:
                setattr(user, "tenant_id", tenant_external_id)

        return tenant
    
    def _get_tenant_from_user(self, user) -> Optional[Tenant]:
        """
        Get tenant from user by querying TenantUser.
        This is a fallback when tenant_id in JWT doesn't match database.
        """
        try:
            import uuid
            # Extract user.id from JWT claims
            user_id = user.claims.get('sub') or user.claims.get('user_id')
            if not user_id:
                return None
            
            auth_user_id = uuid.UUID(user_id)
            
            # Try to find TenantUser by auth_user_id
            tenant_user = TenantUser.objects.filter(
                auth_user_id=auth_user_id
            ).select_related('tenant').first()
            
            if tenant_user and tenant_user.tenant:
                return tenant_user.tenant
            
            # Fallback: Try to find by email if auth_user_id is None (data sync issue)
            user_email = user.claims.get('email') or user.claims.get('user_metadata', {}).get('email')
            if user_email:
                tenant_user = TenantUser.objects.filter(
                    email=user_email,
                    is_active=True
                ).select_related('tenant').first()
                
                if tenant_user and tenant_user.tenant:
                    # Try to fix the sync issue by updating auth_user_id
                    try:
                        tenant_user.auth_user_id = auth_user_id
                        tenant_user.save(update_fields=['auth_user_id'])
                        logger.info(f"Fixed sync: Updated TenantUser {tenant_user.id} with auth_user_id {auth_user_id}")
                    except Exception as e:
                        logger.warning(f"Could not update TenantUser auth_user_id: {e}")
                    
                    return tenant_user.tenant
                    
        except (ValueError, TypeError, AttributeError) as e:
            logger.debug(f"Could not get tenant from user: {e}")
        except Exception as e:
            logger.warning(f"Error getting tenant from user: {e}")
        
        return None
