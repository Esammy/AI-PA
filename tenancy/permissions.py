"""
DRF permission classes for tenant-scoped API views.
"""
from rest_framework.permissions import BasePermission


class IsTenantMember(BasePermission):
    """
    Authenticated user must be an active member of the request's tenant.

    request.tenant can be selected by the client (subdomain or the
    X-Tenant-Subdomain header), so IsAuthenticated alone lets any logged-in
    user act on any tenant. If no tenant can be resolved, access is allowed
    and the view returns its own "tenant not found" response.
    """

    message = 'You do not have access to this tenant'

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if not user or not getattr(user, 'is_authenticated', False):
            return False

        from .models import Tenant
        from .mixins import TenantOwnerRequiredMixin

        tenant = getattr(request, 'tenant', None)
        if tenant is None:
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                tenant = Tenant.objects.by_external_id(tenant_id).first()
        if tenant is None:
            return True

        tenant_user = TenantOwnerRequiredMixin()._get_tenant_user(user, tenant)
        if not tenant_user:
            return False
        request.tenant_user = tenant_user
        return True
