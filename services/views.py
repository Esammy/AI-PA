"""
Views for service OAuth connections (Google Calendar, Gmail, etc.).
"""
from __future__ import annotations

import logging
from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import redirect
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from tenancy.models import ServiceConnection

from .google_oauth import GoogleOAuthService

logger = logging.getLogger(__name__)


class ServiceStatusView(APIView):
    """
    Get status of all service connections for the tenant.
    
    GET /api/v1/services/status/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Get service connection status."""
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

        # Get all service connections for tenant
        connections = ServiceConnection.objects.for_tenant(tenant).filter(is_active=True)

        status_data = {
            'calendar': {},
            'email': {},
        }

        for conn in connections:
            service_data = {
                'connected': True,
                'provider': conn.provider,
                'account_email': conn.service_account_id,
                'connected_at': conn.connected_at.isoformat() if conn.connected_at else None,
                'is_expired': conn.is_expired,
                'needs_refresh': conn.needs_refresh,
            }

            if conn.service_type == ServiceConnection.SERVICE_GOOGLE_CALENDAR:
                service_data['calendar_id'] = conn.calendar_id or 'primary'
                status_data['calendar']['google'] = service_data
            elif conn.service_type == ServiceConnection.SERVICE_GOOGLE_EMAIL:
                status_data['email']['google'] = service_data

        # Add default "not connected" status for missing services
        if 'google' not in status_data['calendar']:
            status_data['calendar']['google'] = {'connected': False}
        if 'google' not in status_data['email']:
            status_data['email']['google'] = {'connected': False}

        return Response(status_data, status=status.HTTP_200_OK)


class GoogleCalendarConnectView(APIView):
    """
    Start Google Calendar OAuth flow.
    
    GET /api/v1/services/calendar/google/connect/
    Query params:
    - redirect_url: Optional URL to redirect to after OAuth (default: frontend callback)
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Start OAuth flow."""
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

        redirect_url = request.query_params.get('redirect_url', '')
        
        # Create state parameter with tenant_id (external_id) and redirect_url
        # We use external_id because that's how tenants are identified throughout the system
        state_data = {
            'tenant_id': tenant.external_id,
            'redirect_url': redirect_url,
        }
        state = urlencode(state_data)

        try:
            oauth_service = GoogleOAuthService()
            auth_url = oauth_service.get_authorization_url(
                service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
                state=state,
            )

            return Response(
                {
                    'authorization_url': auth_url,
                    'message': 'Redirect user to this URL to authorize Google Calendar access',
                },
                status=status.HTTP_200_OK,
            )

        except ValueError as e:
            # OAuth credentials not configured
            return Response(
                {
                    'error': 'Google OAuth not configured',
                    'message': str(e),
                    'setup_required': True,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as e:
            logger.error(f"Failed to generate OAuth URL: {e}", exc_info=True)
            return Response(
                {'error': f'Failed to start OAuth flow: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


@api_view(['GET'])
@permission_classes([])  # No authentication required - Google redirects here
def google_calendar_callback(request):
    """
    Handle Google Calendar OAuth callback.
    
    GET /api/v1/services/calendar/google/callback/
    Query params:
    - code: Authorization code from Google
    - state: State parameter (contains tenant_id and redirect_url)
    
    Note: This endpoint does not require authentication because Google
    redirects here directly. We validate the tenant via the state parameter.
    """
    code = request.query_params.get('code')
    state = request.query_params.get('state', '')

    if not code:
        error_msg = request.query_params.get('error', 'Authorization code is required')
        return Response(
            {'error': error_msg, 'error_description': request.query_params.get('error_description', '')},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not state:
        return Response(
            {'error': 'State parameter is required'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Parse state to get tenant_id and redirect_url
    from urllib.parse import parse_qs
    state_params = parse_qs(state)
    tenant_id_str = state_params.get('tenant_id', [''])[0]
    redirect_url = state_params.get('redirect_url', [''])[0]

    if not tenant_id_str:
        return Response(
            {'error': 'Invalid state parameter: tenant_id missing'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Get tenant from state parameter (not from authentication)
    # Try external_id first, then fallback to primary key (for backward compatibility)
    from tenancy.models import Tenant
    import uuid as uuid_lib
    
    tenant = None
    try:
        # First try by external_id (current method)
        tenant = Tenant.objects.by_external_id(tenant_id_str).get()
    except Tenant.DoesNotExist:
        # Fallback: try as primary key UUID (for old authorization URLs)
        try:
            tenant_uuid = uuid_lib.UUID(tenant_id_str)
            tenant = Tenant.objects.get(id=tenant_uuid)
        except (ValueError, Tenant.DoesNotExist):
            # Neither worked - tenant doesn't exist
            logger.error(f"Tenant lookup failed for tenant_id: {tenant_id_str}")
            if redirect_url:
                return redirect(f"{redirect_url}?success=false&error=tenant_not_found&tenant_id={tenant_id_str}")
            return Response(
                {
                    'error': 'Tenant not found',
                    'tenant_id': tenant_id_str,
                    'hint': 'Make sure you are using a fresh authorization URL. Call /connect/ again after restarting the server.'
                },
                status=status.HTTP_404_NOT_FOUND,
            )

    try:
        try:
            oauth_service = GoogleOAuthService()
        except ValueError as e:
            if redirect_url:
                return redirect(f"{redirect_url}?success=false&error=oauth_not_configured&message={str(e)}")
            return Response(
                {
                    'error': 'Google OAuth not configured',
                    'message': str(e),
                    'setup_required': True,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        
        token_data = oauth_service.exchange_code_for_tokens(
            code=code,
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
        )

        # Get or create service connection
        service_connection, created = ServiceConnection.objects.get_or_create(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
            provider=ServiceConnection.PROVIDER_GOOGLE,
            defaults={
                'access_token': token_data['access_token'],
                'refresh_token': token_data['refresh_token'],
                'expires_at': token_data['expires_at'],
                'service_account_id': token_data['service_account_id'],
                'is_active': True,
            },
        )

        if not created:
            # Update existing connection
            service_connection.access_token = token_data['access_token']
            service_connection.refresh_token = token_data['refresh_token']
            service_connection.expires_at = token_data['expires_at']
            service_connection.service_account_id = token_data['service_account_id']
            service_connection.is_active = True
            service_connection.save()

        # Get calendar ID
        try:
            calendar_id = oauth_service.get_calendar_id(service_connection)
            service_connection.calendar_id = calendar_id
            service_connection.save(update_fields=['calendar_id'])
        except Exception as e:
            logger.warning(f"Failed to get calendar ID: {e}")

        # If redirect_url provided, redirect there
        if redirect_url:
            return redirect(f"{redirect_url}?success=true&service=google_calendar")
        
        return Response(
            {
                'success': True,
                'message': 'Google Calendar connected successfully',
                'service_connection_id': str(service_connection.id),
                'account_email': service_connection.service_account_id,
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Failed to handle OAuth callback: {e}", exc_info=True)
        
        if redirect_url:
            return redirect(f"{redirect_url}?success=false&error={str(e)}")
        
        return Response(
            {'error': f'Failed to connect Google Calendar: {str(e)}'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


class ServiceDisconnectView(APIView):
    """
    Disconnect a service connection.
    
    POST /api/v1/services/disconnect/
    Body: {
        "service_type": "google_calendar",
        "provider": "google"
    }
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        """Disconnect service."""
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

        service_type = request.data.get('service_type')
        provider = request.data.get('provider', 'google')

        if not service_type:
            return Response(
                {'error': 'service_type is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            service_connection = ServiceConnection.objects.for_tenant(tenant).get(
                service_type=service_type,
                provider=provider,
            )

            # Deactivate instead of delete (for audit trail)
            service_connection.is_active = False
            service_connection.save()

            return Response(
                {
                    'success': True,
                    'message': f'{service_type} disconnected successfully',
                },
                status=status.HTTP_200_OK,
            )

        except ServiceConnection.DoesNotExist:
            return Response(
                {'error': 'Service connection not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            logger.error(f"Failed to disconnect service: {e}", exc_info=True)
            return Response(
                {'error': f'Failed to disconnect service: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def oauth_config_check(request):
    """
    Check what OAuth credentials are currently loaded (for debugging).
    
    GET /api/v1/services/oauth-config-check/
    """
    client_id = getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '')
    client_secret = getattr(settings, 'GOOGLE_OAUTH_CLIENT_SECRET', '')
    redirect_uri = getattr(settings, 'GOOGLE_OAUTH_REDIRECT_URI', '')
    
    # Show partial values for verification (first 15 chars, last 10 chars)
    client_id_preview = f"{client_id[:15]}...{client_id[-10:]}" if len(client_id) > 25 else client_id
    client_secret_preview = f"{client_secret[:10]}...{client_secret[-5:]}" if len(client_secret) > 15 else "***" if client_secret else ""
    
    return Response(
        {
            'client_id': {
                'set': bool(client_id),
                'preview': client_id_preview,
                'length': len(client_id),
            },
            'client_secret': {
                'set': bool(client_secret),
                'preview': client_secret_preview,
                'length': len(client_secret),
            },
            'redirect_uri': redirect_uri,
            'all_configured': all([client_id, client_secret, redirect_uri]),
            'note': 'If values are wrong, check .env file and restart Django server',
        },
        status=status.HTTP_200_OK,
    )
