"""
Views for tenancy app - Agent Configuration.
"""
import pytz
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AgentConfig
from .serializers import AgentConfigSerializer, AgentConfigUpdateSerializer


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
        from agents.chat_agent import ChatAgent
        chat_agent = ChatAgent(tenant=tenant)
        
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
