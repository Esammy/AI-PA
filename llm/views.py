"""
Test views for LLM provider module.
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser
from rest_framework.views import APIView

from .factory import LLMProviderFactory


class LLMTestView(APIView):
    """
    Test endpoint for LLM provider.
    
    POST /api/v1/llm/test/
    Body: {
        "prompt": "Your question here",
        "system_prompt": "Optional system prompt",
        "provider": "groq"  // Optional: groq, openai, mistral
    }
    """

    # Diagnostic endpoint: staff only (DRF default permission is AllowAny).
    permission_classes = [IsAdminUser]

    def post(self, request):
        """Test LLM generation with usage tracking."""
        prompt = request.data.get('prompt')
        if not prompt:
            return Response(
                {'error': 'prompt is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Get tenant - try from request first, fallback to manual lookup
        tenant = getattr(request, 'tenant', None)
        tenant_id = getattr(request, 'tenant_id', None)
        
        # If middleware didn't set tenant but we have tenant_id, try to get it manually
        if not tenant and tenant_id:
            from tenancy.models import Tenant
            try:
                tenant = Tenant.objects.by_external_id(tenant_id).get()
                # Set it on request for future use
                request.tenant = tenant
            except Tenant.DoesNotExist:
                return Response(
                    {
                        'error': f'Tenant with ID "{tenant_id}" not found in database.',
                        'suggestion': 'You may need to sign up again to create a tenant, or contact support.',
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )
            except Exception as e:
                return Response(
                    {
                        'error': f'Error resolving tenant: {str(e)}',
                    },
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
        
        if not tenant:
            return Response(
                {
                    'error': 'Tenant not available. Ensure you are authenticated with a valid token that includes tenant_id.',
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        system_prompt = request.data.get('system_prompt')
        provider_name = request.data.get('provider')
        temperature = request.data.get('temperature', 0.7)

        try:
            response = LLMProviderFactory.generate_with_tracking(
                prompt=prompt,
                tenant=tenant,
                system_prompt=system_prompt,
                provider_name=provider_name,
                temperature=temperature,
            )

            return Response(
                {
                    'success': True,
                    'response': response.content,
                    'provider': response.provider,
                    'model': response.model,
                    'tokens': {
                        'prompt': response.prompt_tokens,
                        'completion': response.completion_tokens,
                        'total': response.total_tokens,
                    },
                    'cost': f"${LLMProviderFactory.get_provider(response.provider).calculate_cost(response.prompt_tokens, response.completion_tokens, response.model):.6f}",
                    'finish_reason': response.finish_reason,
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            return Response(
                {
                    'success': False,
                    'error': str(e),
                    'message': 'Failed to generate LLM response. Check your API keys and provider configuration.',
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class LLMProvidersStatusView(APIView):
    """
    Get status of all configured LLM providers.
    
    GET /api/v1/llm/providers/
    """

    # Diagnostic endpoint: staff only (DRF default permission is AllowAny).
    permission_classes = [IsAdminUser]

    def get(self, request):
        """List all available LLM providers and their status."""
        from django.conf import settings
        from .factory import LLMProviderFactory

        # Don't reset the shared registry here: clearing it races with
        # in-flight LLM calls on other threads.
        if not LLMProviderFactory._providers:
            LLMProviderFactory.initialize()

        providers_status = []
        llm_config = getattr(settings, 'LLM_CONFIG', {})
        
        for name, provider in LLMProviderFactory._providers.items():
            # Check if API key is configured (without exposing the actual key)
            api_key_configured = False
            if name == 'groq':
                api_key_configured = bool(llm_config.get('groq_api_key', '').strip())
            elif name == 'openai':
                api_key_configured = bool(llm_config.get('openai_api_key', '').strip())
            elif name == 'mistral':
                api_key_configured = bool(llm_config.get('mistral_api_key', '').strip())
            
            providers_status.append({
                'name': name,
                'provider': provider.get_provider_name(),
                'model': provider.get_model(),
                'available': provider.is_available(),
                'api_key_configured': api_key_configured,
            })

        # Get primary provider
        primary = LLMProviderFactory._fallback_order[0] if LLMProviderFactory._fallback_order else None

        return Response(
            {
                'primary_provider': primary,
                'fallback_order': LLMProviderFactory._fallback_order,
                'providers': providers_status,
                'total_available': sum(1 for p in providers_status if p['available']),
                'note': 'If api_key_configured is false, add the API key to your .env file and restart the server.',
            },
            status=status.HTTP_200_OK,
        )
