"""
Views for tenancy app - Agent Configuration.
"""
import pytz
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AgentConfig, CapabilityPolicy, ROLE_CHOICES, ROLE_BOSS_ASSISTANT, ROLE_PUBLIC_ASSISTANT
from .serializers import AgentConfigSerializer, AgentConfigUpdateSerializer, CapabilityPolicySerializer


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

        try:
            config = AgentConfig.objects.for_tenant(tenant).get()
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

        # Check if config already exists
        if AgentConfig.objects.for_tenant(tenant).exists():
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

        try:
            config = AgentConfig.objects.for_tenant(tenant).get()
        except AgentConfig.DoesNotExist:
            # Create if doesn't exist
            config = AgentConfig.objects.create(tenant=tenant)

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

    try:
        config = AgentConfig.objects.for_tenant(tenant).get()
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
    
    if request.method == 'GET':
        return Response({
            'timezone': tenant.timezone,
            'timezone_name': tenant.get_timezone_string(),
        })
    
    # PUT - update timezone
    new_timezone = request.data.get('timezone', '').strip()
    if not new_timezone:
        return Response(
            {'error': 'timezone is required'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
    # Validate timezone
    try:
        pytz.timezone(new_timezone)
    except pytz.UnknownTimeZoneError:
        return Response(
            {'error': f'Invalid timezone: {new_timezone}. Must be a valid IANA timezone identifier (e.g., "America/New_York", "Europe/London", "Asia/Tokyo").'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
    tenant.timezone = new_timezone
    tenant.save(update_fields=['timezone'])
    
    return Response({
        'timezone': tenant.timezone,
        'timezone_name': tenant.get_timezone_string(),
        'message': 'Timezone updated successfully',
    })
