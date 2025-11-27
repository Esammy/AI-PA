from django.conf import settings
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.views.generic import TemplateView

from tenancy.views import PublicBookingPageView


class LandingPageView(TemplateView):
    """Marketing landing page for the main platform domain."""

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
