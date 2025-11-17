"""
Views for agent orchestration.
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.core.cache import cache
from django.utils import timezone

from .orchestrator import Orchestrator
from tenancy.models import ROLE_PUBLIC_ASSISTANT, ROLE_BOSS_ASSISTANT


class OrchestratorTriggerView(APIView):
    """
    Trigger orchestrator workflow.
    
    POST /api/v1/agents/trigger/
    Body: {
        "input_data": {
            "message": "User wants to schedule a meeting",
            "contact_phone": "+1234567890"
        },
        "channel": "chat" | "webhook" (default: "chat")
    }
    """

    def post(self, request):
        """Trigger orchestrator with input data."""
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            # Fallback: try to get tenant manually
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from tenancy.models import Tenant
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

        input_data = request.data.get('input_data', {})
        channel = request.data.get('channel', 'chat')  # Default to chat

        if not input_data:
            return Response(
                {'error': 'input_data is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            orchestrator = Orchestrator(tenant=tenant)
            result = orchestrator.execute(input_data=input_data, channel=channel)

            # Include chat response if available
            response_data = {
                'success': result['success'],
                'request_id': result['request_id'],
                'status': result['status'],
                'plan': result.get('plan'),
                'agent_results': result.get('agent_results', {}),
                'error': result.get('error'),
            }
            
            # Add chat-specific fields
            if result.get('chat_response'):
                response_data['chat_response'] = result['chat_response']
            if result.get('conversation_id'):
                response_data['conversation_id'] = result['conversation_id']

            return Response(
                response_data,
                status=status.HTTP_200_OK if result['success'] else status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        except Exception as e:
            return Response(
                {
                    'success': False,
                    'error': str(e),
                    'message': 'Orchestrator execution failed',
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class ChatView(APIView):
    """
    Chat endpoint for meeting booking conversations.
    
    POST /api/v1/agents/chat/
    Body: {
        "message": "I want to book a meeting",
        "conversation_id": "optional-uuid"  // For continuing existing conversation
    }
    """

    def post(self, request):
        """Handle chat message."""
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from tenancy.models import Tenant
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

        message = request.data.get('message', '')
        conversation_id = request.data.get('conversation_id')

        if not message:
            return Response(
                {'error': 'message is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            orchestrator = Orchestrator(tenant=tenant)
            result = orchestrator.execute(
                input_data={
                    'message': message,
                    'conversation_id': conversation_id,
                    'agent_role': ROLE_PUBLIC_ASSISTANT,  # default legacy chat acts as public
                },
                channel='chat',
            )

            return Response(
                {
                    'success': result['success'],
                    'request_id': result['request_id'],
                    'status': result['status'],
                    'chat_response': result.get('chat_response'),
                    'conversation_id': result.get('conversation_id'),
                    'needs_more_info': result.get('status') == 'needs_more_info',
                    'agent_results': result.get('agent_results', {}),
                    'error': result.get('error'),
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response(
                {
                    'success': False,
                    'error': str(e),
                    'message': 'Chat processing failed',
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class PublicChatView(APIView):
    """
    Public chat endpoint (constrained assistant).
    
    POST /api/v1/agents/chat/public/
    Body: { "message": "...", "conversation_id": "optional-uuid" }
    """

    def _get_client_ip(self, request):
        xff = request.META.get('HTTP_X_FORWARDED_FOR')
        if xff:
            # X-Forwarded-For may contain multiple IPs, take the first
            return xff.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR', 'unknown')

    def post(self, request):
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from tenancy.models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                except Tenant.DoesNotExist:
                    return Response({'error': 'Tenant not found'}, status=status.HTTP_404_NOT_FOUND)

        if not tenant:
            return Response({'error': 'Tenant not available. Ensure you are authenticated.'}, status=status.HTTP_401_UNAUTHORIZED)

        # Simple rate limiting (per tenant + IP)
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
            # increment with 60s TTL
            if current == 0:
                cache.set(rate_key, 1, timeout=60)
            else:
                cache.incr(rate_key)
        except Exception:
            # If cache unavailable, skip rate limiting
            pass

        message = request.data.get('message', '')
        conversation_id = request.data.get('conversation_id')
        if not message:
            return Response({'error': 'message is required'}, status=status.HTTP_400_BAD_REQUEST)

        orchestrator = Orchestrator(tenant=tenant)
        result = orchestrator.execute(
            input_data={
                'message': message,
                'conversation_id': conversation_id,
                'agent_role': ROLE_PUBLIC_ASSISTANT,
            },
            channel='chat',
        )
        return Response(
            {
                'success': result['success'],
                'request_id': result['request_id'],
                'status': result['status'],
                'chat_response': result.get('chat_response'),
                'conversation_id': result.get('conversation_id'),
                'agent_results': result.get('agent_results', {}),
                'error': result.get('error'),
            },
            status=status.HTTP_200_OK if result.get('success') else status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


class BossChatView(APIView):
    """
    Boss chat endpoint (full-capability assistant).
    
    POST /api/v1/agents/chat/boss/
    Body: { "message": "...", "conversation_id": "optional-uuid" }
    """

    # Note: add stricter permissions when auth middleware is wired (Supabase JWT).
    def post(self, request):
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from tenancy.models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                except Tenant.DoesNotExist:
                    return Response({'error': 'Tenant not found'}, status=status.HTTP_404_NOT_FOUND)

        if not tenant:
            return Response({'error': 'Tenant not available. Ensure you are authenticated.'}, status=status.HTTP_401_UNAUTHORIZED)

        message = request.data.get('message', '')
        conversation_id = request.data.get('conversation_id')
        if not message:
            return Response({'error': 'message is required'}, status=status.HTTP_400_BAD_REQUEST)

        orchestrator = Orchestrator(tenant=tenant)
        result = orchestrator.execute(
            input_data={
                'message': message,
                'conversation_id': conversation_id,
                'agent_role': ROLE_BOSS_ASSISTANT,
            },
            channel='chat',
        )
        return Response(
            {
                'success': result['success'],
                'request_id': result['request_id'],
                'status': result['status'],
                'chat_response': result.get('chat_response'),
                'conversation_id': result.get('conversation_id'),
                'agent_results': result.get('agent_results', {}),
                'error': result.get('error'),
            },
            status=status.HTTP_200_OK if result.get('success') else status.HTTP_500_INTERNAL_SERVER_ERROR,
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

        # Get recent executions
        from django.apps import apps
        AgentExecution = apps.get_model('tenancy', 'AgentExecution')
        
        recent_executions = AgentExecution.objects.for_tenant(tenant).filter(
            agent_type='orchestrator'
        ).order_by('-created_at')[:10]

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
