"""Tenant middleware for enforcing tenant isolation."""
from __future__ import annotations

import logging
from typing import Optional

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, HttpResponseNotFound

from .models import Tenant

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
        if not host or host in self.main_hosts:
            return self.get_response(request)

        subdomain = self._extract_subdomain(host)
        if not subdomain or subdomain in self.reserved_subdomains:
            return self.get_response(request)

        tenant = self._get_tenant(subdomain)
        if not tenant:
            return self._handle_missing_tenant(request, host, subdomain)

        request.tenant = tenant
        request.tenant_id = getattr(tenant, "external_id", str(tenant.id))
        request.subdomain = subdomain
        request.tenant_from_subdomain = True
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
    tenant is active, and exposes it via ``request.tenant``. Unauthenticated
    requests (e.g. Django admin) will simply have ``request.tenant`` set to
    ``None``.
    """

    def __init__(self, get_response):
        self.get_response = get_response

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

    def _get_tenant(self, request: HttpRequest) -> Optional[Tenant]:
        tenant_external_id = getattr(request, "tenant_id", None)
        if not tenant_external_id:
            return None

        try:
            tenant = Tenant.objects.by_external_id(tenant_external_id).get()
        except Tenant.DoesNotExist as exc:
            logger.warning(f"Tenant not found: {tenant_external_id}")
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
