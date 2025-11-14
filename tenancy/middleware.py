"""Tenant middleware for enforcing tenant isolation."""
from __future__ import annotations

import logging
from typing import Optional

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

from .models import Tenant

logger = logging.getLogger(__name__)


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
