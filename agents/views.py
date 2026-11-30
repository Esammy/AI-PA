"""
Views for agent orchestration.

Architecture:
- PublicChatView calls PublicChatAgent directly (simplified, no coordinator)
- BossChatView uses LangGraph workflow (6 specialized agents with orchestrator)
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.core.cache import cache
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
import logging

from tenancy.mixins import TenantOwnerRequiredMixin
from tenancy.models import TenantUser
from core.authentication import SupabaseJWTAuthentication

logger = logging.getLogger(__name__)


class PublicChatView(APIView):
    """
    Public chat endpoint (constrained assistant) - SIMPLIFIED ARCHITECTURE.
    
    Calls PublicChatAgent directly (no coordinator).
    
    POST /api/v1/agents/chat/public/ or /api/chat/public/
    Body: { "message": "...", "conversation_id": "optional-uuid" }
    
    Flow: Request → PublicChatAgent → Tools → Response
    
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
        """
        Extract client IP for rate limiting.

        The left-most X-Forwarded-For entry is client-controlled, so trusting
        it let anyone bypass the rate limit with a random header per request.
        Only honour entries appended by our own proxies (TRUSTED_PROXY_COUNT).
        """
        from django.conf import settings
        proxy_count = getattr(settings, 'TRUSTED_PROXY_COUNT', 0)
        xff = request.META.get('HTTP_X_FORWARDED_FOR')
        if proxy_count and xff:
            entries = [e.strip() for e in xff.split(',') if e.strip()]
            if len(entries) >= proxy_count:
                return entries[-proxy_count]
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
            # Call PublicChatAgent directly (no coordinator)
            from .public_chat_agent import PublicChatAgent
            
            agent = PublicChatAgent(
                tenant=tenant,
                conversation_id=conversation_id
            )
            
            result = agent.execute({
                "message": message,
                "contact_email": request.data.get('contact_email'),
                "contact_name": request.data.get('contact_name'),
            })
            
            # Return agent result
            return Response(
                {
                    'success': result.get('success', False),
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
            # Anonymous endpoint: never return raw exception text (it can
            # contain internal details); it is logged above.
            return Response(
                {
                    'success': False,
                    'error': 'Sorry, something went wrong. Please try again.',
                    'message': 'Failed to process chat message',
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class BossChatView(TenantOwnerRequiredMixin, APIView):
    """
    Boss chat endpoint (full-capability assistant) - LANGGRAPH ARCHITECTURE.
    
    Uses LangGraph workflow with 6 specialized agents.
    
    POST /api/v1/agents/chat/boss/ or /api/chat/boss/
    Body: { "message": "...", "conversation_id": "optional-uuid" }
    
    Flow: Request → LangGraph (orchestrator → specialized agents → responder) → Response
    
    Requires authentication and tenant ownership.
    """
    # Require authentication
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
        """Handle boss chat message with LangGraph workflow."""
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
            # Import LangGraph components
            from .langgraph.graph import create_boss_chat_graph
            from .langgraph.state import initialize_state
            
            # Initialize state from user message and conversation
            initial_state = initialize_state(
                user_message=message,
                conversation_id=conversation_id,
                tenant=tenant,
            )
            
            # Create and run LangGraph workflow
            graph = create_boss_chat_graph(tenant)
            final_state = graph.run(initial_state)
            
            # Extract response and metadata
            response_text = final_state.get("final_response")
            
            # Ensure response_text is always a valid non-empty string
            if not response_text or not isinstance(response_text, str) or not response_text.strip():
                logger.warning(f"Invalid final_response in state: {response_text}, type: {type(response_text)}")
                # Try to get response from agent outputs as fallback
                agent_outputs = final_state.get("agent_outputs", {})
                minutes_output = agent_outputs.get("meeting_minutes", {})
                general_output = agent_outputs.get("general", {})
                
                if minutes_output.get("status") == "success" and minutes_output.get("response"):
                    response_text = minutes_output.get("response")
                elif general_output.get("status") == "handled" and general_output.get("response"):
                    response_text = general_output.get("response")
                else:
                    response_text = "I encountered an error generating a response. Please try again."
            
            # Ensure it's a string and strip whitespace
            response_text = str(response_text).strip()
            if not response_text:
                response_text = "I processed your request but didn't generate a response. Please try again."
            
            intent = final_state.get("intent")
            agent_outputs = final_state.get("agent_outputs", {})
            tool_results = final_state.get("tool_results", [])
            errors = final_state.get("errors", [])
            metadata = final_state.get("metadata", {})
            
            logger.info(f"Returning response to UI: length={len(response_text)}, preview={response_text[:100]}...")
            
            # Create or update conversation
            from tenancy.models import Conversation, ROLE_BOSS_ASSISTANT
            
            try:
                if conversation_id:
                    # Update existing conversation
                    try:
                        conversation = Conversation.objects.for_tenant(tenant).get(id=conversation_id)
                        
                        # Update conversation transcript
                        transcript = conversation.transcript or ""
                        conversation.transcript = (
                            f"{transcript}\n\nUser: {message}\n\nAssistant: {response_text}"
                        )
                        
                        # Update structured messages if available
                        if hasattr(conversation, "messages"):
                            messages = conversation.messages or []
                            messages.extend([
                                {"role": "user", "content": message, "timestamp": timezone.now().isoformat()},
                                {"role": "assistant", "content": response_text, "timestamp": timezone.now().isoformat()},
                            ])
                            # Trim to last 30 messages
                            if len(messages) > 30:
                                messages = messages[-30:]
                            conversation.messages = messages
                        
                        conversation.save()
                    except Conversation.DoesNotExist:
                        logger.warning(f"Conversation {conversation_id} not found, creating new one")
                        conversation_id = None  # Will create new conversation below
                
                # Create new conversation if conversation_id is None
                if not conversation_id:
                    # Generate a subject from the first user message
                    subject = message[:100] if len(message) <= 100 else message[:97] + "..."
                    
                    conversation = Conversation.objects.create(
                        tenant=tenant,
                        agent_role=ROLE_BOSS_ASSISTANT,
                        subject=subject,
                        transcript=f"User: {message}\n\nAssistant: {response_text}",
                        messages=[
                            {"role": "user", "content": message, "timestamp": timezone.now().isoformat()},
                            {"role": "assistant", "content": response_text, "timestamp": timezone.now().isoformat()},
                        ],
                        last_topic=message[:200],  # First 200 chars as topic
                    )
                    conversation_id = str(conversation.id)
                    logger.info(f"Created new conversation {conversation_id} for tenant {tenant.slug}")
                    
            except Exception as e:
                logger.error(f"Failed to create/update conversation: {e}", exc_info=True)
                # Continue even if conversation save fails - don't break the response
            
            # Transform tool_results to match frontend format (type/data instead of tool/result)
            # Frontend expects: [{ type: string, data: any }]
            # Backend sends: [{ tool: string, result: any, timestamp: string }]
            transformed_tool_results = []
            for tr in tool_results:
                if isinstance(tr, dict):
                    # Transform tool/result to type/data format
                    tool_type = tr.get("tool", "unknown")
                    tool_data = tr.get("result")
                    
                    # Only include if data is valid (not None/empty)
                    # Frontend will stringify undefined as "undefined" string, so we must filter out None/undefined
                    if tool_data is not None:
                        # Ensure data is a valid dict or list (not None, not empty string, etc.)
                        if isinstance(tool_data, (dict, list)) and tool_data:
                            transformed_tool_results.append({
                                "type": tool_type,
                                "data": tool_data,
                            })
                        elif isinstance(tool_data, str) and tool_data.strip():
                            # If it's a string, wrap it in a dict
                            transformed_tool_results.append({
                                "type": tool_type,
                                "data": {"message": tool_data},
                            })
            
            # Return LangGraph result (compatible with frontend)
            # Ensure response_text is always a valid string (never None or undefined)
            if not response_text or not isinstance(response_text, str):
                logger.error(f"Invalid response_text before sending to UI: {response_text}, type: {type(response_text)}")
                response_text = "I encountered an error generating a response. Please try again."
            
            response_data = {
                'success': True,
                'response': str(response_text).strip(),  # Ensure it's a string
                'conversation_id': conversation_id,
                'intent': intent,
                'metadata': {
                    'execution_time': metadata.get('execution_time'),
                    'agents_executed': final_state.get('next_agents', []),
                },
            }
            
            # Only include tool_results if there are valid ones (frontend will render them as separate messages)
            if transformed_tool_results:
                response_data['tool_results'] = transformed_tool_results
            
            # Only include errors if there are any
            if errors:
                response_data['errors'] = errors
            
            logger.info(f"Sending response to UI: response_length={len(response_data['response'])}, tool_results_count={len(transformed_tool_results) if transformed_tool_results else 0}")
            
            return Response(
                response_data,
                status=status.HTTP_200_OK,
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


class OrchestratorStatusView(TenantOwnerRequiredMixin, APIView):
    """
    Get orchestrator status and recent executions.
    
    GET /api/v1/agents/status/

    Restricted to owners/admins of the resolved tenant: the default DRF
    permission is AllowAny and request.tenant can come from an
    unauthenticated subdomain/header.
    """

    authentication_classes = [SupabaseJWTAuthentication]

    def get(self, request):
        """Get orchestrator status."""
        tenant = getattr(request, 'tenant', None)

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
