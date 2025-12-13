from django.conf import settings
from django.urls import reverse
from django.views.generic import TemplateView

from core.authentication import SupabaseJWTAuthentication
from tenancy.views import PublicBookingPageView
from tenancy.mixins import TenantOwnerRequiredMixin


class LandingPageView(TemplateView):
    """
    Marketing landing page for the main platform domain.
    
    Always shows the landing page on the main domain (e.g., 127.0.0.1:8000),
    regardless of authentication status. Only redirects to public booking
    page if accessed on a tenant subdomain (e.g., slug.127.0.0.1:8000).
    """

    template_name = "marketing/landing_page.html"

    def dispatch(self, request, *args, **kwargs):
        # Check if we're actually on a tenant subdomain (not just main domain)
        # The SubdomainTenantMiddleware sets tenant_from_subdomain=True only when
        # accessing via subdomain (e.g., slug.127.0.0.1:8000)
        tenant_from_subdomain = getattr(request, "tenant_from_subdomain", False)
        subdomain = getattr(request, "subdomain", None)
        
        # Also check hostname directly as a safeguard
        host = request.get_host().lower()
        if ':' in host:
            host = host.split(':')[0]
        
        # Check if hostname indicates we're on a subdomain
        # Main domains are: localhost, 127.0.0.1, and PLATFORM_DOMAIN
        main_domains = {'localhost', '127.0.0.1'}
        platform_domain = getattr(settings, 'PLATFORM_DOMAIN', '').lstrip('.').lower()
        if platform_domain and platform_domain not in {'localhost', '127.0.0.1'}:
            main_domains.add(platform_domain)
        
        # If hostname is exactly a main domain (no subdomain), always show landing page
        if host in main_domains:
            # We're on main domain - always show landing page regardless of auth status
            return super().dispatch(request, *args, **kwargs)
        
        # If we have tenant_from_subdomain flag, we're on a subdomain - redirect to booking
        if tenant_from_subdomain and subdomain:
            # Redirect to the public booking page for this tenant
            return PublicBookingPageView.as_view()(request, *args, **kwargs)
        
        # Default: show landing page (shouldn't reach here for subdomains)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        platform_domain = getattr(settings, "PLATFORM_DOMAIN", "") or self.request.get_host()
        context.update(
            {
                "platform_domain": platform_domain,
                "slug_check_url": reverse("tenancy:check-slug"),
                "signup_url": reverse("signup"),
                "login_url": reverse("login"),
            }
        )
        return context


class AboutPageView(TemplateView):
    """Static About page using marketing/about.html template."""

    template_name = "marketing/about.html"


class ContactPageView(TemplateView):
    """Static Contact page using marketing/contact.html template."""

    template_name = "marketing/contact.html"


class MinutesPageView(TenantOwnerRequiredMixin, TemplateView):
    """Minutes page – Meeting recording and minutes management UI."""

    template_name = "meeting_minutes/minutes_page.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Derive a friendly user name if available (for the header)
        user = getattr(self.request, "user", None)
        user_name = None
        if user and hasattr(user, "claims"):
            user_name = (
                user.claims.get("name")
                or user.claims.get("user_metadata", {}).get("full_name")
                or user.claims.get("email")
            )

        context.update(
            {
                "is_authenticated": True,
                "user_name": user_name,
                "tenant": getattr(self.request, "tenant", None),
            }
        )
        return context


class ApiDocsView(TemplateView):
    """
    Public API documentation page at /docs.

    Three-column layout:
    - Left: Endpoint navigation
    - Center: Endpoint documentation
    - Right: Code examples
    """

    template_name = "marketing/api_docs.html"