"""
Views for agent orchestration.

Uses Coordinator architecture:
- PublicChatView uses PublicCoordinator
- BossChatView uses BossCoordinator
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.core.cache import cache
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
import logging

from .coordinators import PublicCoordinator, BossCoordinator
from tenancy.mixins import TenantOwnerRequiredMixin
from tenancy.models import TenantUser
from core.authentication import SupabaseJWTAuthentication

logger = logging.getLogger(__name__)


class PublicChatView(APIView):
    """
    Public chat endpoint (constrained assistant) - NEW ARCHITECTURE.
    
    Uses PublicCoordinator for intelligent routing to PublicChatAgent.
    
    POST /api/v1/agents/chat/public/ or /api/chat/public/
    Body: { "message": "...", "conversation_id": "optional-uuid" }
    
    Flow: Request → PublicCoordinator → PublicChatAgent → Tools → Response
    
    Note: CSRF exempted since this is a public endpoint (no authentication required).
    """
    # Exempt from CSRF for public endpoint
    authentication_classes = []
    permission_classes = []

    @method_decorator(csrf_exempt)
    def dispatch(self, request, *args, **kwargs):
        """
        Exempt from CSRF checks but validate Origin header for security.
        This prevents CSRF attacks while allowing legitimate cross-origin requests.
        """
        # Validate Origin header
        origin = request.META.get('HTTP_ORIGIN')
        if origin:
            # Check if origin is allowed
            from django.conf import settings
            allowed_origins = getattr(settings, 'CORS_ALLOWED_ORIGINS', [])
            allowed_regexes = getattr(settings, 'CORS_ALLOWED_ORIGIN_REGEXES', [])
            
            # Check exact match
            origin_allowed = origin in allowed_origins
            
            # Check regex patterns
            if not origin_allowed and allowed_regexes:
                import re
                for pattern in allowed_regexes:
                    if re.match(pattern, origin):
                        origin_allowed = True
                        break
            
            if not origin_allowed:
                from django.http import HttpResponseForbidden
                return HttpResponseForbidden('Origin not allowed')
        
        return super().dispatch(request, *args, **kwargs)

    def _get_client_ip(self, request):
        """Extract client IP for rate limiting."""
        xff = request.META.get('HTTP_X_FORWARDED_FOR')
        if xff:
            # X-Forwarded-For may contain multiple IPs, take the first
            return xff.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR', 'unknown')

    def post(self, request):
        """Handle public chat message with coordinator routing."""
        # Get tenant - try multiple resolution methods
        tenant = getattr(request, 'tenant', None)
        logger.debug(f"PublicChatView.post() - Initial tenant: {tenant}, path: {request.path}")
        
        if not tenant:
            # Try to resolve from X-Tenant-Subdomain header (for API requests from subdomain frontend)
            tenant_subdomain = request.META.get('HTTP_X_TENANT_SUBDOMAIN')
            logger.debug(f"PublicChatView.post() - X-Tenant-Subdomain header: {tenant_subdomain}")
            if tenant_subdomain:
                # Clean the header value
                tenant_subdomain = tenant_subdomain.strip().lower()
                from tenancy.models import Tenant
                try:
                    tenant = Tenant.objects.get(slug=tenant_subdomain, is_active=True)
                    request.tenant = tenant
                    request.tenant_id = tenant.external_id
                    logger.info(f"PublicChatView: Resolved tenant from X-Tenant-Subdomain header: '{tenant_subdomain}' -> {tenant.slug}")
                except Tenant.DoesNotExist:
                    logger.warning(f"PublicChatView: Tenant not found for subdomain: '{tenant_subdomain}'")
        
        if not tenant:
            # Try to resolve from tenant_id (from JWT or other sources)
            tenant_id = getattr(request, 'tenant_id', None)
            logger.debug(f"PublicChatView.post() - tenant_id: {tenant_id}")
            if tenant_id:
                from tenancy.models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                    logger.info(f"PublicChatView: Resolved tenant from tenant_id: {tenant_id}")
                except Tenant.DoesNotExist:
                    logger.warning(f"PublicChatView: Tenant not found for tenant_id: {tenant_id}")

        if not tenant:
            # Log all available headers for debugging
            logger.error(
                f"PublicChatView: Tenant not found. "
                f"Path: {request.path}, "
                f"X-Tenant-Subdomain: {request.META.get('HTTP_X_TENANT_SUBDOMAIN')}, "
                f"tenant_id: {getattr(request, 'tenant_id', None)}, "
                f"Host: {request.get_host()}"
            )
            return Response(
                {'error': 'Tenant not found. Please ensure you are accessing from a valid tenant subdomain.'}, 
                status=status.HTTP_404_NOT_FOUND
            )

        # Rate limiting (per tenant + IP)
        client_ip = self._get_client_ip(request)
        rate_key = f"rl:public_chat:{tenant.id}:{client_ip}"
        try:
            current = cache.get(rate_key, 0)
            limit = 30  # requests per minute
            if current >= limit:
                return Response(
                    {'error': 'Too many requests. Please slow down.'},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
            # Increment with 60s TTL
            if current == 0:
                cache.set(rate_key, 1, timeout=60)
            else:
                cache.incr(rate_key)
        except Exception as e:
            # If cache unavailable, skip rate limiting
            logger.warning(f"Rate limiting cache error: {e}")

        # Validate input
        message = request.data.get('message', '')
        conversation_id = request.data.get('conversation_id')
        if not message:
            return Response(
                {'error': 'message is required'}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Use PublicCoordinator for intelligent routing
            coordinator = PublicCoordinator(tenant=tenant)
            result = coordinator.route(
                message=message,
                conversation_id=conversation_id,
            )
            
            # Return coordinator result
            return Response(
                {
                    'success': result.get('success', False),
                    'request_id': result.get('request_id'),
                    'intent': result.get('intent'),
                    'agent': result.get('agent'),
                    'response': result.get('response'),
                    'conversation_id': result.get('conversation_id'),
                    'needs_more_info': result.get('needs_more_info', False),
                    'agent_results': result.get('agent_results', {}),
                    'error': result.get('error'),
                },
                status=status.HTTP_200_OK if result.get('success') else status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        
        except Exception as e:
            logger.error(f"Public chat error: {e}", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': str(e),
                    'message': 'Failed to process chat message',
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class BossChatView(TenantOwnerRequiredMixin, APIView):
    """
    Boss chat endpoint (full-capability assistant) - NEW ARCHITECTURE.
    
    Uses BossCoordinator for intelligent routing to BossChatAgent.
    
    POST /api/v1/agents/chat/boss/ or /api/chat/boss/
    Body: { "message": "...", "conversation_id": "optional-uuid" }
    
    Flow: Request → BossCoordinator → BossChatAgent → Tools → Response
    
    Phase 5: Requires authentication and tenant ownership.
    """
    # Phase 5: Require authentication
    authentication_classes = [SupabaseJWTAuthentication]
    permission_classes = []  # Permission handled by TenantOwnerRequiredMixin
    
    # Allow owner and admin roles
    allowed_roles = [TenantUser.ROLE_OWNER, TenantUser.ROLE_ADMIN]

    def dispatch(self, *args, **kwargs):
        """
        No CSRF exemption needed - JWT authentication provides CSRF protection.
        The Authorization header cannot be set by malicious cross-origin requests.
        """
        return super().dispatch(*args, **kwargs)

    def post(self, request):
        """Handle boss chat message with coordinator routing."""
        # Tenant and user are already validated by TenantOwnerRequiredMixin
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            return Response(
                {'error': 'Tenant not available'}, 
                status=status.HTTP_404_NOT_FOUND
            )

        # Validate input
        message = request.data.get('message', '')
        conversation_id = request.data.get('conversation_id')
        if not message:
            return Response(
                {'error': 'message is required'}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Use BossCoordinator for intelligent routing
            coordinator = BossCoordinator(tenant=tenant)
            result = coordinator.route(
                message=message,
                conversation_id=conversation_id,
            )
            
            # Return coordinator result
            return Response(
                {
                    'success': result.get('success', False),
                    'request_id': result.get('request_id'),
                    'intent': result.get('intent'),
                    'agent': result.get('agent'),
                    'response': result.get('response'),
                    'conversation_id': result.get('conversation_id'),
                    'tool_results': result.get('agent_results', {}),
                    'error': result.get('error'),
                },
                status=status.HTTP_200_OK if result.get('success') else status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        
        except Exception as e:
            logger.error(f"Boss chat error: {e}", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': str(e),
                    'message': 'Failed to process chat message',
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class OrchestratorStatusView(APIView):
    """
    Get orchestrator status and recent executions.
    
    GET /api/v1/agents/status/
    """

    def get(self, request):
        """Get orchestrator status."""
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from tenancy.models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                except Tenant.DoesNotExist:
                    pass

        if not tenant:
            return Response(
                {'error': 'Tenant not available'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # Get recent executions with optimized query
        from django.apps import apps
        AgentExecution = apps.get_model('tenancy', 'AgentExecution')
        
        recent_executions = AgentExecution.objects.for_tenant(tenant).filter(
            agent_type='orchestrator'
        ).select_related('tenant').order_by('-created_at')[:10]

        executions_data = []
        for exec in recent_executions:
            executions_data.append({
                'id': str(exec.id),
                'name': exec.name,
                'status': exec.status,
                'correlation_id': exec.correlation_id,
                'started_at': exec.started_at.isoformat() if exec.started_at else None,
                'completed_at': exec.completed_at.isoformat() if exec.completed_at else None,
                'duration_seconds': exec.duration_seconds,
            })

        return Response(
            {
                'orchestrator_status': 'active',
                'recent_executions': executions_data,
                'total_executions': AgentExecution.objects.for_tenant(tenant).filter(
                    agent_type='orchestrator'
                ).count(),
            },
            status=status.HTTP_200_OK,
        )
