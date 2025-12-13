"""
App Views for /app/* routes
New authenticated app shell routes following UI/UX specification.
"""
from django.views.generic import TemplateView
from django.http import Http404

from .mixins import TenantOwnerRequiredMixin
from tenancy.models import TenantUser, Tenant


class AppDashboardView(TenantOwnerRequiredMixin, TemplateView):
    """
    Dashboard page at /app/dashboard/
    
    Shows overview, quick actions, stats, and onboarding checklist.
    """
    template_name = 'app/dashboard.html'
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def dispatch(self, request, *args, **kwargs):
        """Redirect to tenant subdomain if accessed on main domain."""
        tenant = getattr(request, 'tenant', None)
        tenant_user = getattr(request, 'tenant_user', None)
        
        # If no tenant but we have tenant_user, redirect to tenant subdomain
        if not tenant and tenant_user and tenant_user.tenant:
            tenant = tenant_user.tenant
            # Build tenant subdomain URL
            scheme = 'https' if request.is_secure() else 'http'
            host = request.get_host()
            if ':' in host:
                host = host.split(':')[0]
            port = f":{request.get_port()}" if request.get_port() not in (80, 443) else ''
            
            # For localhost, subdomains work directly
            if host in ('localhost', '127.0.0.1'):
                redirect_url = f"{scheme}://{tenant.slug}.{host}{port}/app/dashboard/"
            else:
                # For production, extract domain after first dot
                parts = host.split('.')
                if len(parts) > 1:
                    domain = '.'.join(parts[1:])
                else:
                    domain = host
                redirect_url = f"{scheme}://{tenant.slug}.{domain}{port}/app/dashboard/"
            
            from django.shortcuts import redirect
            return redirect(redirect_url)
        
        # If no tenant and no tenant_user, redirect to login
        if not tenant:
            from django.shortcuts import redirect
            return redirect('login')
        
        return super().dispatch(request, *args, **kwargs)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        user = getattr(self.request, 'user', None)
        
        if not tenant:
            raise Http404("Dashboard not found.")
        
        # Get user info
        user_email = None
        user_name = None
        if user and hasattr(user, 'claims'):
            user_email = user.claims.get('email') or user.claims.get('user_metadata', {}).get('email')
            user_name = user.claims.get('name') or user.claims.get('user_metadata', {}).get('full_name') or user_email
        
        # Get onboarding status
        from tenancy.models import ServiceConnection, TenantPreference
        calendar_connected = ServiceConnection.objects.for_tenant(tenant).filter(
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
            is_active=True
        ).exists()
        
        timezone_set = tenant.timezone and tenant.timezone != 'UTC'
        
        from tenancy.models import AgentConfig
        assistant_configured = AgentConfig.objects.for_tenant(tenant).exists()
        
        # Upcoming meetings (simple placeholder - can be enhanced in Phase 3)
        try:
            from tenancy.models import CalendarEvent
            upcoming_meetings = CalendarEvent.objects.for_tenant(tenant).filter(
                end_time__gte=timezone.now()
            ).order_by('start_time')[:5]
        except Exception:
            upcoming_meetings = []
        
        # Get recent activity (placeholder - will be implemented in Phase 3)
        recent_bookings = []
        recent_chats = []
        
        context.update({
            'tenant': tenant,
            'user_name': user_name or 'User',
            'user_email': user_email,
            'calendar_connected': calendar_connected,
            'timezone_set': timezone_set,
            'assistant_configured': assistant_configured,
            'upcoming_meetings': upcoming_meetings,
            'recent_bookings': recent_bookings,
            'recent_chats': recent_chats,
            'booking_url': tenant.get_booking_url(self.request),
        })
        return context


class AppChatView(TenantOwnerRequiredMixin, TemplateView):
    """
    Boss Chat page at /app/chat/
    
    Full chat interface for managing calendar via AI assistant.
    """
    template_name = 'app/chat.html'
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        user = getattr(self.request, 'user', None)
        
        if not tenant:
            raise Http404("Chat page not found.")
        
        # Get user info
        user_email = None
        user_name = None
        if user and hasattr(user, 'claims'):
            user_email = user.claims.get('email') or user.claims.get('user_metadata', {}).get('email')
            user_name = user.claims.get('name') or user.claims.get('user_metadata', {}).get('full_name') or user_email
        
        # Check calendar connection
        from tenancy.models import ServiceConnection
        calendar_connected = ServiceConnection.objects.for_tenant(tenant).filter(
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
            is_active=True
        ).exists()
        
        context.update({
            'tenant': tenant,
            'user_name': user_name or 'User',
            'user_email': user_email,
            'calendar_connected': calendar_connected,
            'api_endpoint': '/api/chat/boss/',
        })
        return context


class AppMeetingsView(TenantOwnerRequiredMixin, TemplateView):
    """
    Meetings/Minutes page at /app/meetings/
    
    Recording controls and meeting minutes list.
    """
    template_name = 'app/meetings.html'
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        
        if not tenant:
            raise Http404("Meetings page not found.")
        
        # Get meeting minutes (placeholder - will be implemented in Phase 5)
        from meeting_minutes.models import MeetingMinutes
        minutes = MeetingMinutes.objects.for_tenant(tenant).order_by('-generated_at')[:20]
        
        context.update({
            'tenant': tenant,
            'minutes': minutes,
        })
        return context


class AppSettingsBaseView(TenantOwnerRequiredMixin, TemplateView):
    """
    Settings base page at /app/settings/
    
    Redirects to profile settings by default.
    """
    template_name = 'app/settings/base.html'
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def get(self, request, *args, **kwargs):
        # Redirect to profile by default
        from django.shortcuts import redirect
        return redirect('app:settings-profile')


class AppSettingsProfileView(TenantOwnerRequiredMixin, TemplateView):
    """
    Profile settings page at /app/settings/profile/
    """
    template_name = 'app/settings/profile.html'
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        user = getattr(self.request, 'user', None)
        
        if not tenant:
            raise Http404("Settings not found.")
        
        # Get user info
        user_email = None
        user_name = None
        if user and hasattr(user, 'claims'):
            user_email = user.claims.get('email') or user.claims.get('user_metadata', {}).get('email')
            user_name = user.claims.get('name') or user.claims.get('user_metadata', {}).get('full_name') or user_email
        
        # Get timezones for select
        import pytz
        timezones = [(tz, tz.replace('_', ' ')) for tz in pytz.all_timezones]
        
        # Get platform domain
        from django.conf import settings
        platform_domain = getattr(settings, 'PLATFORM_DOMAIN', 'localhost').lstrip('.') or 'localhost'
        
        context.update({
            'tenant': tenant,
            'user_name': user_name or 'User',
            'user_email': user_email,
            'timezones': timezones,
            'platform_domain': platform_domain,
        })
        return context


class AppSettingsAssistantView(TenantOwnerRequiredMixin, TemplateView):
    """
    Assistant settings page at /app/settings/assistant/
    """
    template_name = 'app/settings/assistant.html'
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        
        if not tenant:
            raise Http404("Settings not found.")
        
        # Get agent configs
        from tenancy.models import AgentConfig, ROLE_BOSS_ASSISTANT, ROLE_PUBLIC_ASSISTANT
        
        boss_config = AgentConfig.objects.for_tenant(tenant).filter(
            agent_role=ROLE_BOSS_ASSISTANT
        ).first()
        
        public_config = AgentConfig.objects.for_tenant(tenant).filter(
            agent_role=ROLE_PUBLIC_ASSISTANT
        ).first()
        
        context.update({
            'tenant': tenant,
            'boss_config': boss_config,
            'public_config': public_config,
        })
        return context


class AppSettingsIntegrationsView(TenantOwnerRequiredMixin, TemplateView):
    """
    Integrations settings page at /app/settings/integrations/
    """
    template_name = 'app/settings/integrations.html'
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        
        if not tenant:
            raise Http404("Settings not found.")
        
        # Get service connections
        from tenancy.models import ServiceConnection
        
        calendar_connection = ServiceConnection.objects.for_tenant(tenant).filter(
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
            is_active=True
        ).first()
        
        email_connection = ServiceConnection.objects.for_tenant(tenant).filter(
            service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
            is_active=True
        ).first()
        
        context.update({
            'tenant': tenant,
            'calendar_connection': calendar_connection,
            'email_connection': email_connection,
        })
        return context


class AppSettingsLinksView(TenantOwnerRequiredMixin, TemplateView):
    """
    Links & API settings page at /app/settings/links/
    
    Shows booking link, boss chat link, and API endpoints.
    This content was moved from the old dashboard.
    """
    template_name = 'app/settings/links.html'
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        
        if not tenant:
            raise Http404("Settings not found.")
        
        # Generate all tenant URLs (pass request to get correct protocol/port)
        booking_url = tenant.get_booking_url(self.request)
        boss_chat_url = tenant.get_boss_url(self.request)
        api_base_url = tenant.get_api_base_url(self.request)
        
        context.update({
            'tenant': tenant,
            'tenant_name': tenant.name,
            'tenant_slug': tenant.slug,
            'booking_url': booking_url,
            'boss_chat_url': boss_chat_url,
            'public_api_endpoint': f'{api_base_url}chat/public/',
            'boss_api_endpoint': f'{api_base_url}chat/boss/',
        })
        return context

