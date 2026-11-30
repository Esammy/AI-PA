"""
Views for tenancy app - Agent Configuration and Tenant Pages.
"""
import logging
import pytz
from django.conf import settings
from django.shortcuts import render, redirect
from django.views.generic import TemplateView
from django.http import Http404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from .models import AgentConfig, CapabilityPolicy, ROLE_CHOICES, ROLE_BOSS_ASSISTANT, ROLE_PUBLIC_ASSISTANT, Tenant, TenantUser
from .serializers import AgentConfigSerializer, AgentConfigUpdateSerializer, CapabilityPolicySerializer
from .mixins import TenantOwnerRequiredMixin
from django.contrib.auth.decorators import login_required
from django.utils.decorators import method_decorator

logger = logging.getLogger(__name__)


def _tenant_access_error(request, tenant):
    """
    Verify the authenticated user belongs to ``tenant``.

    ``request.tenant`` may come from the client-controlled X-Tenant-Subdomain
    header, so it must never be trusted on its own. Members may read; only
    owners/admins may modify. Returns a Response on failure, else None, and
    sets ``request.tenant_user`` on success.
    """
    from rest_framework.permissions import SAFE_METHODS
    from .mixins import TenantOwnerRequiredMixin

    tenant_user = TenantOwnerRequiredMixin()._get_tenant_user(request.user, tenant)
    if not tenant_user:
        return Response(
            {'error': 'You do not have access to this tenant'},
            status=status.HTTP_403_FORBIDDEN,
        )
    if request.method not in SAFE_METHODS and tenant_user.role not in (
        TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN,
    ):
        return Response(
            {'error': 'Permission denied. Only owners and admins can change this.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    request.tenant_user = tenant_user
    return None


class SlugCheckThrottle(SimpleRateThrottle):
    """Throttle class dedicated to slug availability checks."""

    scope = 'slug_check'

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        if not ident:
            return None
        return self.cache_format % {'scope': self.scope, 'ident': ident}


class SlugAvailabilityView(APIView):
    """
    Public endpoint to determine if a tenant slug/subdomain is available.
    """

    authentication_classes: list = []
    permission_classes: list = []
    throttle_classes = [SlugCheckThrottle]

    def get(self, request):
        raw_slug = (request.query_params.get('slug') or request.query_params.get('desired_slug') or '').strip()
        sanitized = Tenant.sanitize_slug(raw_slug)
        platform_domain = getattr(settings, 'PLATFORM_DOMAIN', 'localhost').lstrip('.') or 'localhost'
        reserved = set(getattr(settings, 'RESERVED_SUBDOMAINS', []))

        if not sanitized:
            return Response(
                {
                    'available': False,
                    'slug': '',
                    'message': 'Use lowercase letters, numbers, or single hyphens.',
                    'suggestions': Tenant.suggest_alternative_slugs(raw_slug or 'tenant'),
                    'domain': platform_domain,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        is_reserved = sanitized in reserved
        is_taken = Tenant.objects.filter(slug=sanitized).exists()
        available = not is_reserved and not is_taken

        data = {
            'slug': sanitized,
            'available': available,
            'domain': platform_domain,
        }

        if available:
            data['message'] = 'This subdomain is available.'
            return Response(data, status=status.HTTP_200_OK)

        data['message'] = 'This subdomain is reserved.' if is_reserved else 'This subdomain is already taken.'
        data['suggestions'] = Tenant.suggest_alternative_slugs(sanitized)
        return Response(data, status=status.HTTP_200_OK)


class AgentConfigView(APIView):
    """
    Get or create agent configuration for the tenant.
    
    GET /api/v1/agent-config/
    POST /api/v1/agent-config/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get agent configuration for the tenant."""
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            # Fallback: try to get tenant manually
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from .models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                except Tenant.DoesNotExist:
                    return Response(
                        {'error': 'Tenant not found'},
                        status=status.HTTP_404_NOT_FOUND,
                    )
        
        if not tenant:
            return Response(
                {'error': 'Tenant not available. Ensure you are authenticated.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        access_error = _tenant_access_error(request, tenant)
        if access_error:
            return access_error

        try:
            config = AgentConfig.objects.for_tenant(tenant).get(agent_role=ROLE_BOSS_ASSISTANT)
            serializer = AgentConfigSerializer(config)
            return Response(serializer.data, status=status.HTTP_200_OK)
        except AgentConfig.DoesNotExist:
            # Return default config structure
            return Response(
                {
                    'id': None,
                    'tenant_id': str(tenant.id),
                    'tenant_name': tenant.name,
                    'persona_name': '',
                    'persona_description': '',
                    'tone': 'professional',
                    'language_style': 'clear',
                    'greeting_message': '',
                    'response_style': {},
                    'custom_instructions': '',
                    'chat_agent_config': {},
                    'calendar_agent_config': {},
                    'email_agent_config': {},
                    'is_active': True,
                    'metadata': {},
                },
                status=status.HTTP_200_OK,
            )

    def post(self, request):
        """Create agent configuration for the tenant."""
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            # Fallback: try to get tenant manually
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from .models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                except Tenant.DoesNotExist:
                    return Response(
                        {'error': 'Tenant not found'},
                        status=status.HTTP_404_NOT_FOUND,
                    )
        
        if not tenant:
            return Response(
                {'error': 'Tenant not available. Ensure you are authenticated.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        access_error = _tenant_access_error(request, tenant)
        if access_error:
            return access_error

        # Check if config already exists
        if AgentConfig.objects.for_tenant(tenant).filter(agent_role=ROLE_BOSS_ASSISTANT).exists():
            return Response(
                {'error': 'Agent configuration already exists. Use PATCH to update.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = AgentConfigSerializer(data=request.data, context={'request': request})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AgentConfigUpdateView(APIView):
    """
    Update agent configuration for the tenant.
    
    PATCH /api/v1/agent-config/
    PUT /api/v1/agent-config/
    """

    permission_classes = [IsAuthenticated]

    def patch(self, request):
        """Partially update agent configuration."""
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            # Fallback: try to get tenant manually
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from .models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                except Tenant.DoesNotExist:
                    return Response(
                        {'error': 'Tenant not found'},
                        status=status.HTTP_404_NOT_FOUND,
                    )
        
        if not tenant:
            return Response(
                {'error': 'Tenant not available. Ensure you are authenticated.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        access_error = _tenant_access_error(request, tenant)
        if access_error:
            return access_error

        try:
            config = AgentConfig.objects.for_tenant(tenant).get(agent_role=ROLE_BOSS_ASSISTANT)
        except AgentConfig.DoesNotExist:
            # Create if doesn't exist
            config = AgentConfig.objects.create(tenant=tenant, agent_role=ROLE_BOSS_ASSISTANT)

        serializer = AgentConfigUpdateSerializer(config, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            # Return full config
            full_serializer = AgentConfigSerializer(config)
            return Response(full_serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def put(self, request):
        """Full update agent configuration."""
        return self.patch(request)  # Same as PATCH for now


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def agent_config_preview(request):
    """
    Preview how the agent configuration affects the system prompt.
    
    GET /api/v1/agent-config/preview/
    """
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        # Fallback: try to get tenant manually
        tenant_id = getattr(request, 'tenant_id', None)
        if tenant_id:
            from .models import Tenant
            try:
                tenant = Tenant.objects.by_external_id(tenant_id).get()
                request.tenant = tenant
            except Tenant.DoesNotExist:
                return Response(
                    {'error': 'Tenant not found'},
                    status=status.HTTP_404_NOT_FOUND,
                )
    
    if not tenant:
        return Response(
            {'error': 'Tenant not available. Ensure you are authenticated.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    access_error = _tenant_access_error(request, tenant)
    if access_error:
        return access_error

    try:
        config = AgentConfig.objects.for_tenant(tenant).get(agent_role=ROLE_BOSS_ASSISTANT)
    except AgentConfig.DoesNotExist:
        config = None

    # Generate preview of system prompt
    try:
        from agents.public_chat_agent import PublicChatAgent
        chat_agent = PublicChatAgent(tenant=tenant)
        
        # Get the system prompt that would be used
        preview_prompt = chat_agent._build_system_prompt()
    except Exception as e:
        preview_prompt = f"Error generating preview: {str(e)}"
    
    return Response(
        {
            'has_config': config is not None,
            'preview_system_prompt': preview_prompt,
            'config_summary': {
                'persona_name': config.persona_name if config else None,
                'tone': config.tone if config else 'professional',
                'language_style': config.language_style if config else 'clear',
            } if config else None,
        },
        status=status.HTTP_200_OK,
    )


class AgentConfigByRoleView(APIView):
    """
    Get or update agent configuration for a specific role.

    GET /api/v1/agent-config/{agent_role}/
    PUT /api/v1/agent-config/{agent_role}/
    """

    permission_classes = [IsAuthenticated]

    def _resolve_tenant(self, request):
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from .models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                except Tenant.DoesNotExist:
                    return None, Response({'error': 'Tenant not found'}, status=status.HTTP_404_NOT_FOUND)
        if not tenant:
            return None, Response({'error': 'Tenant not available. Ensure you are authenticated.'}, status=status.HTTP_401_UNAUTHORIZED)
        access_error = _tenant_access_error(request, tenant)
        if access_error:
            return None, access_error
        return tenant, None

    def get(self, request, agent_role: str):
        # Validate role
        valid_roles = {choice[0] for choice in ROLE_CHOICES}
        if agent_role not in valid_roles:
            return Response({'error': f'Invalid agent_role. Must be one of {sorted(list(valid_roles))}'}, status=status.HTTP_400_BAD_REQUEST)

        tenant, error_response = self._resolve_tenant(request)
        if error_response:
            return error_response

        try:
            config = AgentConfig.objects.for_tenant(tenant).get(agent_role=agent_role)
            serializer = AgentConfigSerializer(config)
            return Response(serializer.data, status=status.HTTP_200_OK)
        except AgentConfig.DoesNotExist:
            # Return default skeleton
            return Response(
                {
                    'id': None,
                    'tenant_id': str(tenant.id),
                    'tenant_name': tenant.name,
                    'agent_role': agent_role,
                    'persona_name': '',
                    'persona_description': '',
                    'tone': 'professional',
                    'language_style': 'clear',
                    'greeting_message': '',
                    'response_style': {},
                    'custom_instructions': '',
                    'chat_agent_config': {},
                    'calendar_agent_config': {},
                    'email_agent_config': {},
                    'is_active': True,
                    'metadata': {},
                },
                status=status.HTTP_200_OK,
            )

    def put(self, request, agent_role: str):
        # Validate role
        valid_roles = {choice[0] for choice in ROLE_CHOICES}
        if agent_role not in valid_roles:
            return Response({'error': f'Invalid agent_role. Must be one of {sorted(list(valid_roles))}'}, status=status.HTTP_400_BAD_REQUEST)

        tenant, error_response = self._resolve_tenant(request)
        if error_response:
            return error_response

        try:
            config = AgentConfig.objects.for_tenant(tenant).get(agent_role=agent_role)
        except AgentConfig.DoesNotExist:
            config = AgentConfig.objects.create(tenant=tenant, agent_role=agent_role)

        data = dict(request.data or {})
        data['agent_role'] = agent_role  # enforce path role
        serializer = AgentConfigUpdateSerializer(config, data=data, partial=False)
        if serializer.is_valid():
            serializer.save()
            return Response(AgentConfigSerializer(config).data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CapabilityPolicyView(APIView):
    """
    Get or update capability policy for a specific role.

    GET /api/v1/agents/policy/{agent_role}/
    PUT /api/v1/agents/policy/{agent_role}/
    """

    permission_classes = [IsAuthenticated]

    def _resolve_tenant(self, request):
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from .models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                except Tenant.DoesNotExist:
                    return None, Response({'error': 'Tenant not found'}, status=status.HTTP_404_NOT_FOUND)
        if not tenant:
            return None, Response({'error': 'Tenant not available. Ensure you are authenticated.'}, status=status.HTTP_401_UNAUTHORIZED)
        access_error = _tenant_access_error(request, tenant)
        if access_error:
            return None, access_error
        return tenant, None

    def get(self, request, agent_role: str):
        valid_roles = {choice[0] for choice in ROLE_CHOICES}
        if agent_role not in valid_roles:
            return Response({'error': f'Invalid agent_role. Must be one of {sorted(list(valid_roles))}'}, status=status.HTTP_400_BAD_REQUEST)

        tenant, error_response = self._resolve_tenant(request)
        if error_response:
            return error_response

        try:
            policy = CapabilityPolicy.objects.for_tenant(tenant).get(agent_role=agent_role)
            return Response(CapabilityPolicySerializer(policy).data, status=status.HTTP_200_OK)
        except CapabilityPolicy.DoesNotExist:
            # Return suggested defaults
            defaults = {
                'agent_role': agent_role,
                'allowed_tools': (
                    ["calendar.freeBusy.read", "calendar.events.insert:public_bookings"]
                    if agent_role == ROLE_PUBLIC_ASSISTANT else
                    ["calendar.freeBusy.read", "calendar.events.read", "calendar.events.insert:primary", "email.send:any", "reporting.notify:any"]
                ),
                'redaction_rules': (
                    {"strip_internal_emails": True, "drop_fields": ["internal_notes"]}
                    if agent_role == ROLE_PUBLIC_ASSISTANT else {}
                ),
                'context_max_tokens': 1536 if agent_role == ROLE_PUBLIC_ASSISTANT else 4096,
                'llm_temperature_override': None,
            }
            return Response(
                {
                    'id': None,
                    'tenant_id': str(tenant.id),
                    'tenant_name': tenant.name,
                    **defaults,
                },
                status=status.HTTP_200_OK,
            )

    def put(self, request, agent_role: str):
        valid_roles = {choice[0] for choice in ROLE_CHOICES}
        if agent_role not in valid_roles:
            return Response({'error': f'Invalid agent_role. Must be one of {sorted(list(valid_roles))}'}, status=status.HTTP_400_BAD_REQUEST)

        tenant, error_response = self._resolve_tenant(request)
        if error_response:
            return error_response

        try:
            policy = CapabilityPolicy.objects.for_tenant(tenant).get(agent_role=agent_role)
            serializer = CapabilityPolicySerializer(policy, data={**request.data, 'agent_role': agent_role}, partial=False, context={'request': request})
        except CapabilityPolicy.DoesNotExist:
            serializer = CapabilityPolicySerializer(data={**request.data, 'agent_role': agent_role}, context={'request': request})

        if serializer.is_valid():
            policy = serializer.save(tenant=tenant)
            return Response(CapabilityPolicySerializer(policy).data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def tenant_timezone(request):
    """
    Get or update tenant timezone.
    
    GET: Returns current timezone
    PUT: Updates timezone (requires 'timezone' in request body)
    
    GET /api/v1/tenancy/timezone/
    PUT /api/v1/tenancy/timezone/
    """
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        # Fallback: try to get tenant manually
        tenant_id = getattr(request, 'tenant_id', None)
        if tenant_id:
            from .models import Tenant
            try:
                tenant = Tenant.objects.by_external_id(tenant_id).get()
                request.tenant = tenant
            except Tenant.DoesNotExist:
                return Response(
                    {'error': 'Tenant not found'},
                    status=status.HTTP_404_NOT_FOUND,
                )
    
    if not tenant:
        return Response(
            {'error': 'Tenant not available. Ensure you are authenticated.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    access_error = _tenant_access_error(request, tenant)
    if access_error:
        return access_error
    
    if request.method == 'GET':
        return Response({
            'timezone': tenant.timezone,
            'timezone_name': tenant.get_timezone_string(),
        })
    
    # PUT - update timezone and optionally company_name
    # Check if user has permission to update tenant settings
    tenant_user = getattr(request, 'tenant_user', None)
    if not tenant_user or tenant_user.role not in [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]:
        return Response(
            {'error': 'Permission denied. Only owners and admins can update tenant settings.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    new_timezone = str(request.data.get('timezone') or '').strip()
    company_name = str(request.data.get('company_name') or '').strip()
    
    update_fields = []
    
    if new_timezone:
        # Validate timezone
        try:
            pytz.timezone(new_timezone)
        except pytz.UnknownTimeZoneError:
            return Response(
                {'error': f'Invalid timezone: {new_timezone}. Must be a valid IANA timezone identifier (e.g., "America/New_York", "Europe/London", "Asia/Tokyo").'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tenant.timezone = new_timezone
        update_fields.append('timezone')
    
    if company_name:
        if len(company_name) > 255:
            return Response(
                {'error': 'company_name must be at most 255 characters'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tenant.name = company_name
        update_fields.append('name')
    
    if not update_fields:
        return Response(
            {'error': 'Either timezone or company_name must be provided'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
    tenant.save(update_fields=update_fields)
    
    return Response({
        'timezone': tenant.timezone,
        'timezone_name': tenant.get_timezone_string(),
        'company_name': tenant.name,
        'message': 'Settings updated successfully',
    })


# ============================================================================
# Phase 2: Tenant Subdomain Pages (Placeholder Views)
# ============================================================================

class PublicBookingPageView(TemplateView):
    """
    Public booking page for tenant subdomains.
    
    URL: https://{tenant-slug}.yourplatform.com/
    Purpose: Chat interface for visitors to book meetings
    
    Phase 3: Full UI implementation with modern chat interface.
    """
    template_name = 'tenancy/public_booking_page.html'
    
    def dispatch(self, request, *args, **kwargs):
        """Check that this is accessed on a tenant subdomain."""
        tenant = getattr(request, 'tenant', None)
        
        # If tenant not set by middleware, try to resolve from header
        if not tenant:
            tenant_subdomain = request.META.get('HTTP_X_TENANT_SUBDOMAIN')
            if tenant_subdomain:
                from .models import Tenant
                try:
                    tenant = Tenant.objects.get(slug=tenant_subdomain, is_active=True)
                    request.tenant = tenant
                    request.tenant_id = tenant.external_id
                    request.subdomain = tenant_subdomain
                    logger.info(f"PublicBookingPageView: Resolved tenant from X-Tenant-Subdomain header: {tenant_subdomain}")
                except Tenant.DoesNotExist:
                    logger.warning(f"PublicBookingPageView: Tenant not found for subdomain: {tenant_subdomain}")
        
        if not tenant:
            from django.http import Http404
            logger.warning(f"PublicBookingPageView: No tenant found for request. Host: {request.get_host()}, X-Tenant-Subdomain: {request.META.get('HTTP_X_TENANT_SUBDOMAIN')}")
            raise Http404("Booking page not found.")
        return super().dispatch(request, *args, **kwargs)
    
    def get_context_data(self, **kwargs):
        """Provide context data for the booking page template."""
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        
        # Tenant check already done in dispatch, but double-check for safety
        if not tenant:
            context['error'] = 'Tenant not found'
            return context
        
        # Build full booking URL for sharing (pass request to get correct protocol/port)
        booking_url = tenant.get_booking_url(self.request) or f"https://{tenant.slug}.yourplatform.com/"
        
        context.update({
            'tenant': tenant,
            'tenant_name': tenant.name,
            'tenant_slug': tenant.slug,
            'api_endpoint': '/api/chat/public/',
            'page_title': f'Book a meeting with {tenant.name}',
            'page_description': f'Schedule a meeting with {tenant.name} using AI assistant',
            'booking_page_title': f'Book with {tenant.name}',
            'booking_url': booking_url,
        })
        return context


class BossChatPageView(TemplateView):
    """
    Legacy boss chat page - redirects to /app/chat/
    
    URL: https://{tenant-slug}.yourplatform.com/boss/
    Purpose: Redirect to new app chat
    
    This view is kept for backward compatibility but redirects to the new app structure.
    """
    def dispatch(self, request, *args, **kwargs):
        """Redirect to new app chat."""
        tenant = getattr(request, 'tenant', None)
        
        # If on tenant subdomain, redirect to app chat
        if tenant:
            return redirect('app:chat')
        
        # If on main site, return 404
        raise Http404("Boss chat page not found.")
    
    def get_context_data(self, **kwargs):
        """Provide context data for the boss chat page template."""
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        user = getattr(self.request, 'user', None)
        tenant_user = getattr(self.request, 'tenant_user', None)
        
        # Tenant and user are already validated by TenantOwnerRequiredMixin
        if not tenant:
            context['error'] = 'Tenant not found'
            return context
        
        # Get user info from tenant_user or user object
        user_email = None
        user_name = None
        auth_token = None
        
        if tenant_user:
            user_email = tenant_user.email
            user_name = tenant_user.full_name or tenant_user.email
        elif user:
            # Fallback to user object
            if hasattr(user, 'email'):
                user_email = user.email
            if hasattr(user, 'get_full_name'):
                user_name = user.get_full_name() or user_email
            elif hasattr(user, 'claims'):
                # SupabaseUser
                user_email = user.claims.get('email') or user.claims.get('user_metadata', {}).get('email')
                user_name = user.claims.get('name') or user.claims.get('user_metadata', {}).get('full_name') or user_email
        
        # Get JWT token from Authorization header if present
        auth_header = self.request.META.get('HTTP_AUTHORIZATION', '')
        if auth_header.startswith('Bearer '):
            auth_token = auth_header.split(' ', 1)[1]
        elif hasattr(user, 'claims'):
            # For SupabaseUser, we'd need to get the token from the request
            # This is typically handled client-side, so we'll leave it as None
            # The client should send the token in the Authorization header
            pass
        
        # Check calendar connection
        from tenancy.models import ServiceConnection
        calendar_connected = ServiceConnection.objects.for_tenant(tenant).filter(
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
            is_active=True
        ).exists()
        
        context.update({
            'tenant': tenant,
            'user': user,
            'tenant_user': tenant_user,
            'tenant_name': tenant.name,
            'user_email': user_email,
            'user_name': user_name or 'User',
            'calendar_connected': calendar_connected,
            'api_endpoint': '/api/chat/boss/',
            'auth_token': auth_token,
            'page_title': f'Manage Your Calendar - {tenant.name}',
            'page_description': f'AI-powered calendar management for {tenant.name}',
        })
        return context


# ============================================================================
# Phase 6: User Dashboard
# ============================================================================

class DashboardView(TemplateView):
    """
    Legacy dashboard view - redirects to /app/dashboard/
    
    URL: /dashboard/ (on tenant subdomain)
    Purpose: Redirect to new app dashboard
    
    This view is kept for backward compatibility but redirects to the new app structure.
    """
    def dispatch(self, request, *args, **kwargs):
        """Redirect to new app dashboard."""
        tenant = getattr(request, 'tenant', None)
        
        # If on tenant subdomain, redirect to app dashboard
        if tenant:
            return redirect('app:dashboard')
        
        # If on main site, show error or redirect to login
        # Check if user is authenticated
        user = getattr(request, 'user', None)
        if user and hasattr(user, 'is_authenticated') and user.is_authenticated:
            # Try to get tenant from user metadata
            if hasattr(user, 'claims'):
                user_metadata = user.claims.get('user_metadata', {})
                tenant_slug = user_metadata.get('desired_slug') or user_metadata.get('tenant_slug')
                if tenant_slug:
                    # Construct tenant subdomain URL
                    host = request.get_host().split(':')[0]
                    port = request.get_port()
                    protocol = 'https' if request.is_secure() else 'http'
                    # Extract platform domain (everything after first dot)
                    if '.' in host:
                        import re
                        platform_domain = re.sub(r'^[^.]+\.', '', host)
                    else:
                        platform_domain = host
                    tenant_url = f"{protocol}://{tenant_slug}.{platform_domain}"
                    if port and port not in [80, 443]:
                        tenant_url += f":{port}"
                    return redirect(f"{tenant_url}/app/dashboard/")
        
        # Otherwise, redirect to login
        return redirect('login')
