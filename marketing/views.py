from django.conf import settings
from django.urls import reverse
from django.views.generic import TemplateView

from core.authentication import SupabaseJWTAuthentication
from tenancy.views import PublicBookingPageView
from tenancy.mixins import TenantOwnerRequiredMixin


class LandingPageView(TemplateView):
    """
    Marketing landing page for the main platform domain.

    NOTE: On tenant subdomains, this view previously redirected to the
    public booking page. If you want tenant roots to show the marketing
    page instead, remove the redirect in dispatch().
    """

    template_name = "marketing/landing_page.html"

    def dispatch(self, request, *args, **kwargs):
        tenant = getattr(request, "tenant", None)
        if tenant:
            # If the request already resolved to a tenant (subdomain),
            # route them straight to their public booking experience.
            return PublicBookingPageView.as_view()(request, *args, **kwargs)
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
