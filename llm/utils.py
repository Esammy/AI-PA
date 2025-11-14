"""
Utility functions for LLM operations.
"""
from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from django.http import HttpRequest

if TYPE_CHECKING:
    from tenancy.models import Tenant

from .factory import LLMProviderFactory


def get_tenant_from_request(request: HttpRequest) -> Optional['Tenant']:
    """
    Extract tenant from request object.

    Args:
        request: Django HTTP request

    Returns:
        Tenant instance or None
    """
    return getattr(request, 'tenant', None)


def get_llm_for_request(request: HttpRequest, provider_name: Optional[str] = None):
    """
    Get LLM provider for a request with tenant context.

    Args:
        request: Django HTTP request
        provider_name: Optional preferred provider

    Returns:
        LLM provider instance

    Raises:
        ValueError: If tenant is not available
        RuntimeError: If no LLM providers are available
    """
    tenant = get_tenant_from_request(request)
    if not tenant:
        raise ValueError("Tenant not available in request. Ensure TenantMiddleware is enabled.")

    provider = LLMProviderFactory.get_provider_with_fallback(provider_name)
    if not provider:
        raise RuntimeError("No LLM providers available")

    return provider

