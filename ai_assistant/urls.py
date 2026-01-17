"""
URL configuration for ai_assistant project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView
from core.views import AuthStatusView, HealthCheckView, CookieCheckView
from marketing.views import LandingPageView, AboutPageView, ContactPageView, MinutesPageView, ApiDocsView

# Import tenant URL patterns and views
from tenancy.urls import tenant_urlpatterns
from tenancy.views import PublicBookingPageView, BossChatPageView, DashboardView
from auth_accounts.views import LoginPageView, SignupPageView

# ============================================================================
# Phase 2: Tenant Subdomain URL Routing
# ============================================================================
# Tenant URLs are included at the root level. Views check for request.tenant
# and return 404 if accessed on main site (non-tenant subdomain).
# ============================================================================

# Main site URL patterns (www.yourplatform.com or yourplatform.com)
# These are matched first, so admin, auth, etc. work on main site
urlpatterns = [
    path('', LandingPageView.as_view(), name='home'),
    path('admin/', admin.site.urls),
    path('api-auth/', include('rest_framework.urls')),
    path('health/', HealthCheckView.as_view(), name='health-check'),
    
    # API Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
    
    path('api/v1/auth-status/', AuthStatusView.as_view(), name='auth-status'),
    path('api/v1/internal/cookie-check/', CookieCheckView.as_view(), name='cookie-check'),
    path('api/v1/', include('auth_accounts.urls')),
    path('api/v1/llm/', include('llm.urls')),
    path('api/v1/agents/', include('agents.urls')),
    path('api/v1/', include('tenancy.urls')),
    path('api/v1/services/', include('services.urls')),
    path('api/v1/dashboard/', include('dashboard.urls')),

    # Meeting transcription token endpoint (used by frontend to obtain short-lived WS token)
    path('api/v1/minutes/', include('meeting_transcription.urls')),
]

# Authentication pages (work on both main site and tenant subdomains)
# Phase 5: Login and Signup pages
urlpatterns.extend([
    path('login/', LoginPageView.as_view(), name='login'),
    path('signup/', SignupPageView.as_view(), name='signup'),
    # Phase 6: Dashboard (works on both main site and tenant subdomains)
    # Keep old route for backward compatibility
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    # New app routes (Phase 0: Foundation)
    path('app/', include('tenancy.app_urls')),
    # General pages
    path('about/', AboutPageView.as_view(), name='about'),
    path('contact/', ContactPageView.as_view(), name='contact'),
    path('docs/', ApiDocsView.as_view(), name='api-docs'),
    # Minutes page (requires authentication) - keep for backward compatibility
    path('minutes/', MinutesPageView.as_view(), name='minutes-page'),
])

# Tenant subdomain URL patterns (johndoe.yourplatform.com)
# These are included after main site URLs. Views will check for request.tenant
# and return 404 if accessed on main site.
# Note: We include tenant_urlpatterns directly (it's a list of path() objects)
urlpatterns.extend(tenant_urlpatterns)

# API endpoints with shorter paths for tenant subdomains
# /api/chat/public/ instead of /api/v1/agents/chat/public/
# Note: We use direct paths to avoid namespace conflicts
from agents.views import PublicChatView, BossChatView
from django.views.decorators.csrf import csrf_exempt

urlpatterns.extend([
    path('api/chat/public/', csrf_exempt(PublicChatView.as_view()), name='tenant-api-public-chat'),
    path('api/chat/boss/', csrf_exempt(BossChatView.as_view()), name='tenant-api-boss-chat'),
])

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
