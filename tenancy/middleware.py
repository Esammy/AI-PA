"""Tenant middleware for enforcing tenant isolation."""
from __future__ import annotations

from typing import Optional

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

from .models import Tenant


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
        request.tenant = self._get_tenant(request)
        return self.get_response(request)

    def _get_tenant(self, request: HttpRequest) -> Optional[Tenant]:
        tenant_external_id = getattr(request, "tenant_id", None)
        if not tenant_external_id:
            return None

        try:
            tenant = Tenant.objects.by_external_id(tenant_external_id).get()
        except Tenant.DoesNotExist as exc:
            raise PermissionDenied("Tenant not registered") from exc

        if not tenant.is_active:
            raise PermissionDenied("Tenant is inactive")

        user = getattr(request, "user", None)
        if user is not None and hasattr(user, "tenant_id"):
            setattr(user, "tenant", tenant)

        return tenant
