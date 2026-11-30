"""
Views for service OAuth connections (Google Calendar, Gmail, etc.).
"""
from __future__ import annotations

import logging
from urllib.parse import urlencode

from datetime import timezone as dt_timezone, timedelta

from django.conf import settings
from django.shortcuts import redirect
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework import serializers
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from tenancy.permissions import IsTenantMember
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django_ratelimit.decorators import ratelimit

from services.focus_time_service import FocusTimeService
from services.notification_service import DailySummaryService, NotificationService
from services.optimal_time_service import OptimalTimeService
from services.preference_learning import PreferenceLearningService
from services.wellness_service import WellnessService
from tenancy.models import CalendarEvent, ServiceConnection, TenantPreference

from .google_oauth import GoogleOAuthService
from .microsoft_oauth import MicrosoftOAuthService
from .utils import sign_oauth_state, verify_oauth_state, validate_redirect_url

logger = logging.getLogger(__name__)


def _redirect_with_params(redirect_url, **params):
    """Redirect to redirect_url with URL-encoded query params, respecting an existing query string."""
    from urllib.parse import urlencode
    sep = '&' if '?' in redirect_url else '?'
    return redirect(f"{redirect_url}{sep}{urlencode(params)}")


class _TenantPreferenceUpdateSerializer(serializers.ModelSerializer):
    DICT_FIELDS = ('energy_pattern', 'preferred_meeting_times')
    LIST_FIELDS = ('work_days', 'no_meeting_days', 'focus_time_blocks')

    class Meta:
        model = TenantPreference
        fields = [
            'work_start_time', 'work_end_time', 'work_days',
            'min_meeting_duration', 'max_meeting_duration', 'buffer_time_minutes',
            'max_meetings_per_day', 'focus_time_blocks', 'deep_work_duration',
            'reminder_lead_time', 'daily_summary_time', 'weekly_planning_day',
            'energy_pattern', 'preferred_meeting_times', 'no_meeting_days',
            'lunch_time_start', 'lunch_time_end', 'proactivity_level', 'communication_style',
        ]

    def validate(self, attrs):
        errors = {}
        for field in self.DICT_FIELDS:
            if field in attrs and not isinstance(attrs[field], dict):
                errors[field] = 'Must be an object.'
        for field in self.LIST_FIELDS:
            if field in attrs and not isinstance(attrs[field], list):
                errors[field] = 'Must be a list.'
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


def _bounded_int_param(request, name, default, minimum, maximum):
    """Parse an integer query param, falling back to default and clamping to [minimum, maximum]."""
    try:
        value = int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


def _ensure_timezone_aware(dt):
    """
    Ensure datetime is timezone-aware.
    
    Args:
        dt: datetime object (may be naive or aware)
    
    Returns:
        timezone-aware datetime or None
    """
    if dt is None:
        return None
    
    if timezone.is_naive(dt):
        # Assume UTC if naive (Google OAuth returns UTC)
        return timezone.make_aware(dt, dt_timezone.utc)
    
    return dt


class ServiceStatusView(APIView):
    """
    Get status of all service connections for the tenant.
    
    GET /api/v1/services/status/
    """

    permission_classes = [IsAuthenticated, IsTenantMember]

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
            elif conn.service_type == ServiceConnection.SERVICE_OUTLOOK_CALENDAR:
                service_data['calendar_id'] = conn.calendar_id or ''
                status_data['calendar']['microsoft'] = service_data
            elif conn.service_type == ServiceConnection.SERVICE_OUTLOOK_EMAIL:
                status_data['email']['microsoft'] = service_data

        # Add default "not connected" status for missing services
        if 'google' not in status_data['calendar']:
            status_data['calendar']['google'] = {'connected': False}
        if 'google' not in status_data['email']:
            status_data['email']['google'] = {'connected': False}
        if 'microsoft' not in status_data['calendar']:
            status_data['calendar']['microsoft'] = {'connected': False}
        if 'microsoft' not in status_data['email']:
            status_data['email']['microsoft'] = {'connected': False}
        
        # Add WhatsApp status (always connected via Twilio sandbox)
        from django.conf import settings
        whatsapp_configured = bool(
            settings.TWILIO_ACCOUNT_SID and 
            settings.TWILIO_AUTH_TOKEN and 
            settings.TWILIO_WHATSAPP_FROM
        )
        
        status_data['whatsapp'] = {
            'connected': whatsapp_configured,
            'phone_number': settings.TWILIO_WHATSAPP_FROM.replace('whatsapp:', '') if whatsapp_configured else None,
            'sandbox': True,
            'display_name': tenant.name,
        }

        return Response(status_data, status=status.HTTP_200_OK)


@method_decorator(csrf_exempt, name='dispatch')
class GoogleCalendarConnectView(APIView):
    """
    Start Google Calendar OAuth flow.
    
    GET /api/v1/services/calendar/google/connect/
    Query params:
    - redirect_url: Optional URL to redirect to after OAuth (default: frontend callback)
    """

    permission_classes = [IsAuthenticated, IsTenantMember]

    def initial(self, request, *args, **kwargs):
        """
        Override to resolve tenant after authentication.
        DRF's initial() runs authentication first, then we can resolve tenant.
        """
        # Call parent initial() to run authentication
        super().initial(request, *args, **kwargs)
        
        logger.info(f"GoogleCalendarConnectView.initial() - user: {getattr(request, 'user', None)}, tenant: {getattr(request, 'tenant', None)}, tenant_id: {getattr(request, 'tenant_id', None)}, tenant_user: {getattr(request, 'tenant_user', None)}")
        
        # Now that authentication is done, try to resolve tenant if not already set
        if not getattr(request, 'tenant', None):
            self._resolve_tenant(request)
            logger.info(f"After _resolve_tenant() - tenant: {getattr(request, 'tenant', None)}")

    def _resolve_tenant(self, request):
        """Resolve tenant from various sources."""
        tenant = getattr(request, 'tenant', None)
        
        # Try tenant_id from authentication
        if not tenant:
            tenant_id = getattr(request, 'tenant_id', None)
            if tenant_id:
                from tenancy.models import Tenant
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    request.tenant = tenant
                    logger.info(f"Resolved tenant from tenant_id in initial(): {tenant_id} -> {tenant.slug}")
                except Tenant.DoesNotExist:
                    logger.warning(f"Tenant not found for tenant_id: {tenant_id}")
        
        # Try tenant_user from authentication
        if not tenant:
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user and tenant_user.tenant:
                tenant = tenant_user.tenant
                request.tenant = tenant
                logger.info(f"Resolved tenant from tenant_user in initial(): {tenant.slug}")

    def get(self, request):
        """Start OAuth flow."""
        # Tenant should be resolved in initial(), but check again as fallback
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            # Fallback: try to resolve again (shouldn't be needed, but just in case)
            self._resolve_tenant(request)
            tenant = getattr(request, 'tenant', None)
        
        if not tenant:
            logger.error(f"Tenant not available for request to {request.path}. User: {getattr(request, 'user', None)}, tenant_id: {getattr(request, 'tenant_id', None)}, tenant_user: {getattr(request, 'tenant_user', None)}")
            return Response(
                {'error': 'Tenant not available. Ensure you are authenticated and belong to a tenant.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        redirect_url = request.query_params.get('redirect_url', '')
        
        # Validate redirect URL if provided
        if redirect_url and not validate_redirect_url(redirect_url):
            return Response(
                {
                    'error': 'Invalid redirect URL',
                    'message': 'The provided redirect URL is not in the allowed whitelist.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        
        # Create state parameter with tenant_id (external_id) and redirect_url
        # We use external_id because that's how tenants are identified throughout the system
        state_data = {
            'tenant_id': tenant.external_id,
            'redirect_url': redirect_url,
        }
        # Sign state parameter with HMAC to prevent tampering
        state = sign_oauth_state(state_data)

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


@ratelimit(key='ip', rate='100/h', method='GET', block=False)  # Higher limit, don't block - Google redirects here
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

    # Verify and parse signed state parameter
    state_params = verify_oauth_state(state)
    if not state_params:
        logger.warning("Invalid or tampered OAuth state parameter")
        return Response(
            {'error': 'Invalid or tampered state parameter'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
    tenant_id_str = state_params.get('tenant_id', '')
    redirect_url = state_params.get('redirect_url', '')

    if not tenant_id_str:
        return Response(
            {'error': 'Invalid state parameter: tenant_id missing'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
    # Validate redirect URL if provided
    if redirect_url and not validate_redirect_url(redirect_url):
        logger.warning(f"Invalid redirect URL in OAuth state: {redirect_url}")
        return Response(
            {'error': 'Invalid redirect URL in state parameter'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
    # Try to get tenant from authenticated user if available (for additional security)
    authenticated_tenant = getattr(request, 'tenant', None)
    if authenticated_tenant and tenant_id_str != authenticated_tenant.external_id:
        logger.warning(
            f"Tenant mismatch: authenticated={authenticated_tenant.external_id}, "
            f"state={tenant_id_str}"
        )
        return Response(
            {'error': 'Tenant mismatch - state parameter does not match authenticated user'},
            status=status.HTTP_403_FORBIDDEN,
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
                return _redirect_with_params(redirect_url, success='false', error='tenant_not_found')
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
                return _redirect_with_params(redirect_url, success='false', error='oauth_not_configured')
            return Response(
                {
                    'error': 'Google OAuth not configured',
                    'message': str(e),
                    'setup_required': True,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        
        # ✅ Phase 1: Exchange code for tokens (now includes both Calendar + Gmail scopes)
        token_data = oauth_service.exchange_code_for_tokens(
            code=code,
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
        )

        # Google only returns a refresh_token on first consent. Never write
        # None (NOT NULL column) or overwrite a stored working refresh token.
        token_defaults = {
            'access_token': token_data['access_token'],
            'expires_at': _ensure_timezone_aware(token_data.get('expires_at')),
            'service_account_id': token_data['service_account_id'],
            'is_active': True,
            'connected_at': timezone.now(),
        }
        if token_data.get('refresh_token'):
            token_defaults['refresh_token'] = token_data['refresh_token']

        # ✅ Phase 1: Create/Update Calendar connection
        calendar_conn, calendar_created = ServiceConnection.objects.update_or_create(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
            provider=ServiceConnection.PROVIDER_GOOGLE,
            defaults=dict(token_defaults),
        )
        
        # ✅ Phase 1: Also create/update Email connection (same tokens!)
        email_conn, email_created = ServiceConnection.objects.update_or_create(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_GOOGLE_EMAIL,
            provider=ServiceConnection.PROVIDER_GOOGLE,
            defaults=dict(token_defaults),
        )

        logger.info(
            f"✅ OAuth callback successful for tenant {tenant.id}: "
            f"Calendar {'created' if calendar_created else 'updated'}, "
            f"Email {'created' if email_created else 'updated'}"
        )

        # Get calendar ID for calendar connection
        try:
            calendar_id = oauth_service.get_calendar_id(calendar_conn)
            calendar_conn.calendar_id = calendar_id
            calendar_conn.save(update_fields=['calendar_id'])
        except Exception as e:
            logger.warning(f"Failed to get calendar ID: {e}")

        # If redirect_url provided, redirect there
        if redirect_url:
            return _redirect_with_params(redirect_url, success='true', service='google_calendar', email_connected='true')
        
        return Response(
            {
                'success': True,
                'message': 'Google Calendar and Gmail connected successfully',
                'calendar_connection_id': str(calendar_conn.id),
                'email_connection_id': str(email_conn.id),
                'account_email': calendar_conn.service_account_id,
                'services_connected': ['calendar', 'email'],
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        logger.error(f"Failed to handle OAuth callback: {e}", exc_info=True)
        
        if redirect_url:
            return _redirect_with_params(redirect_url, success='false', error='connection_failed')
        
        return Response(
            {'error': f'Failed to connect Google Calendar: {str(e)}'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@method_decorator(csrf_exempt, name='dispatch')
class OutlookCalendarConnectView(APIView):
    """Start Microsoft Outlook Calendar OAuth flow. GET /api/v1/services/calendar/outlook/connect/"""

    permission_classes = [IsAuthenticated, IsTenantMember]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not getattr(request, 'tenant', None):
            self._resolve_tenant(request)

    def _resolve_tenant(self, request):
        tenant = getattr(request, 'tenant', None)
        if not tenant and getattr(request, 'tenant_id', None):
            from tenancy.models import Tenant
            try:
                tenant = Tenant.objects.by_external_id(request.tenant_id).get()
                request.tenant = tenant
            except Tenant.DoesNotExist:
                pass
        if not tenant:
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user and tenant_user.tenant:
                request.tenant = tenant_user.tenant

    def get(self, request):
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            self._resolve_tenant(request)
            tenant = getattr(request, 'tenant', None)
        if not tenant:
            return Response(
                {'error': 'Tenant not available. Ensure you are authenticated and belong to a tenant.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        redirect_url = request.query_params.get('redirect_url', '')
        if redirect_url and not validate_redirect_url(redirect_url):
            return Response(
                {'error': 'Invalid redirect URL', 'message': 'The provided redirect URL is not in the allowed whitelist.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        state_data = {
            'tenant_id': tenant.external_id,
            'redirect_url': redirect_url,
            'service_type': ServiceConnection.SERVICE_OUTLOOK_CALENDAR,
        }
        state = sign_oauth_state(state_data)
        try:
            oauth_service = MicrosoftOAuthService()
            auth_url = oauth_service.get_authorization_url(
                service_type=ServiceConnection.SERVICE_OUTLOOK_CALENDAR,
                state=state,
            )
            return Response(
                {'authorization_url': auth_url, 'message': 'Redirect user to this URL to authorize Microsoft Outlook access'},
                status=status.HTTP_200_OK,
            )
        except ValueError as e:
            return Response(
                {'error': 'Outlook OAuth not configured', 'message': str(e), 'setup_required': True},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as e:
            logger.error(f"Failed to generate Outlook OAuth URL: {e}", exc_info=True)
            return Response(
                {'error': f'Failed to start OAuth flow: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


@ratelimit(key='ip', rate='100/h', method='GET', block=False)
@api_view(['GET'])
@permission_classes([])
def outlook_calendar_callback(request):
    """Handle Microsoft Outlook OAuth callback. GET /api/v1/services/calendar/outlook/callback/"""
    code = request.query_params.get('code')
    state = request.query_params.get('state', '')
    if not code:
        return Response(
            {'error': request.query_params.get('error', 'Authorization code is required')},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not state:
        return Response({'error': 'State parameter is required'}, status=status.HTTP_400_BAD_REQUEST)
    state_params = verify_oauth_state(state)
    if not state_params:
        return Response({'error': 'Invalid or tampered state parameter'}, status=status.HTTP_400_BAD_REQUEST)
    tenant_id_str = state_params.get('tenant_id', '')
    redirect_url = state_params.get('redirect_url', '')
    if not tenant_id_str:
        return Response({'error': 'Invalid state parameter: tenant_id missing'}, status=status.HTTP_400_BAD_REQUEST)
    if redirect_url and not validate_redirect_url(redirect_url):
        return Response({'error': 'Invalid redirect URL in state parameter'}, status=status.HTTP_400_BAD_REQUEST)
    from tenancy.models import Tenant
    import uuid as uuid_lib
    tenant = None
    try:
        tenant = Tenant.objects.by_external_id(tenant_id_str).get()
    except Tenant.DoesNotExist:
        try:
            tenant = Tenant.objects.get(id=uuid_lib.UUID(tenant_id_str))
        except (ValueError, Tenant.DoesNotExist):
            if redirect_url:
                return _redirect_with_params(redirect_url, success='false', error='tenant_not_found')
            return Response({'error': 'Tenant not found'}, status=status.HTTP_404_NOT_FOUND)
    try:
        try:
            oauth_service = MicrosoftOAuthService()
        except ValueError as e:
            if redirect_url:
                return _redirect_with_params(redirect_url, success='false', error='oauth_not_configured')
            return Response({'error': 'Outlook OAuth not configured', 'message': str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        token_data = oauth_service.exchange_code_for_tokens(
            code=code,
            service_type=ServiceConnection.SERVICE_OUTLOOK_CALENDAR,
        )
        calendar_conn, _ = ServiceConnection.objects.update_or_create(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_OUTLOOK_CALENDAR,
            provider=ServiceConnection.PROVIDER_MICROSOFT,
            defaults={
                'access_token': token_data['access_token'],
                'refresh_token': token_data.get('refresh_token') or '',
                'expires_at': _ensure_timezone_aware(token_data.get('expires_at')),
                'service_account_id': token_data.get('service_account_id', ''),
                'is_active': True,
                'connected_at': timezone.now(),
            },
        )
        email_conn, _ = ServiceConnection.objects.update_or_create(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_OUTLOOK_EMAIL,
            provider=ServiceConnection.PROVIDER_MICROSOFT,
            defaults={
                'access_token': token_data['access_token'],
                'refresh_token': token_data.get('refresh_token') or '',
                'expires_at': _ensure_timezone_aware(token_data.get('expires_at')),
                'service_account_id': token_data.get('service_account_id', ''),
                'is_active': True,
                'connected_at': timezone.now(),
            },
        )
        try:
            cal_id = oauth_service.get_calendar_id(calendar_conn)
            calendar_conn.calendar_id = cal_id
            calendar_conn.save(update_fields=['calendar_id'])
        except Exception as e:
            logger.warning(f"Failed to get Outlook calendar ID: {e}")
        if redirect_url:
            return _redirect_with_params(redirect_url, success='true', service='outlook_calendar', email_connected='true')
        return Response(
            {
                'success': True,
                'message': 'Microsoft Outlook Calendar and Email connected successfully',
                'calendar_connection_id': str(calendar_conn.id),
                'email_connection_id': str(email_conn.id),
                'account_email': calendar_conn.service_account_id,
                'services_connected': ['calendar', 'email'],
            },
            status=status.HTTP_200_OK,
        )
    except Exception as e:
        logger.error(f"Failed to handle Outlook OAuth callback: {e}", exc_info=True)
        if redirect_url:
            return _redirect_with_params(redirect_url, success='false', error='connection_failed')
        return Response({'error': f'Failed to connect Outlook: {str(e)}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class ServiceDisconnectView(APIView):
    """
    Disconnect a service connection.
    
    POST /api/v1/services/disconnect/
    Body: {
        "service_type": "google_calendar",
        "provider": "google"
    }
    """

    permission_classes = [IsAuthenticated, IsTenantMember]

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

            # Deactivate instead of delete (for audit trail). The OAuth
            # callback stores the same token set on every service row of this
            # provider (e.g. Google calendar + email), so deactivate them all
            # and clear the tokens; otherwise the sibling row keeps a live
            # refresh token with the full combined scopes.
            ServiceConnection.objects.for_tenant(tenant).filter(
                provider=service_connection.provider,
            ).update(is_active=False, access_token='', refresh_token='')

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
                {'error': 'Failed to disconnect service'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


@api_view(['GET'])
@permission_classes([IsAdminUser])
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
    
    return Response(
        {
            'client_id': {
                'set': bool(client_id),
                'preview': client_id_preview,
                'length': len(client_id),
            },
            'client_secret': {
                'set': bool(client_secret),
            },
            'redirect_uri': redirect_uri,
            'all_configured': all([client_id, client_secret, redirect_uri]),
            'note': 'If values are wrong, check .env file and restart Django server',
        },
        status=status.HTTP_200_OK,
    )


# Phase 1: Preferences API Endpoints
@api_view(['GET', 'POST', 'PATCH'])
@permission_classes([IsAuthenticated, IsTenantMember])
def preferences_view(request):
    """
    Get or update tenant preferences.
    
    GET: Retrieve current preferences
    POST/PATCH: Update preferences
    """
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
    
    if request.method == 'GET':
        prefs, _ = TenantPreference.objects.get_or_create(tenant=tenant)
        
        return Response({
            'work_start_time': str(prefs.work_start_time),
            'work_end_time': str(prefs.work_end_time),
            'work_days': prefs.work_days,
            'min_meeting_duration': prefs.min_meeting_duration,
            'max_meeting_duration': prefs.max_meeting_duration,
            'buffer_time_minutes': prefs.buffer_time_minutes,
            'max_meetings_per_day': prefs.max_meetings_per_day,
            'focus_time_blocks': prefs.focus_time_blocks,
            'deep_work_duration': prefs.deep_work_duration,
            'reminder_lead_time': prefs.reminder_lead_time,
            'daily_summary_time': str(prefs.daily_summary_time) if prefs.daily_summary_time else None,
            'weekly_planning_day': prefs.weekly_planning_day,
            'energy_pattern': prefs.energy_pattern,
            'preferred_meeting_times': prefs.preferred_meeting_times,
            'no_meeting_days': prefs.no_meeting_days,
            'lunch_time_start': str(prefs.lunch_time_start),
            'lunch_time_end': str(prefs.lunch_time_end),
            'proactivity_level': prefs.proactivity_level,
            'communication_style': prefs.communication_style,
        })
    
    # POST/PATCH: Update preferences
    prefs, _ = TenantPreference.objects.get_or_create(tenant=tenant)
    
    # Validate with a serializer: the old loop saved arbitrary types, so bad
    # numbers crashed save() (500) and wrong JSON shapes (e.g. a string
    # energy_pattern) were stored and later crashed the scheduling services.
    serializer = _TenantPreferenceUpdateSerializer(prefs, data=request.data, partial=True)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    update_fields = [f for f in serializer.validated_data]
    if update_fields:
        serializer.save()

    return Response({
        'success': True,
        'message': f'Updated {len(update_fields)} preference(s)',
        'updated_fields': update_fields
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated, IsTenantMember])
def learn_preferences_from_history(request):
    """
    Analyze user's meeting history and automatically update preferences.
    Phase 1: Preference Learning Service
    """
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
    
    learning_service = PreferenceLearningService(tenant)
    result = learning_service.analyze_and_update_preferences()
    
    return Response(result, status=status.HTTP_200_OK if result.get('status') == 'success' else status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantMember])
def preference_suggestions(request):
    """
    Get AI-suggested preference changes based on current patterns.
    """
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
    
    # Get current preferences
    prefs, _ = TenantPreference.objects.get_or_create(tenant=tenant)
    
    suggestions = []
    
    # Suggest work hours if not set
    if not prefs.work_days:
        suggestions.append({
            'field': 'work_days',
            'suggestion': ['monday', 'tuesday', 'wednesday', 'thursday', 'friday'],
            'reason': 'Default work week'
        })
    
    # Suggest buffer time if meetings are often back-to-back
    if prefs.buffer_time_minutes < 15:
        suggestions.append({
            'field': 'buffer_time_minutes',
            'suggestion': 15,
            'reason': 'Recommended minimum buffer between meetings'
        })
    
    return Response({
        'suggestions': suggestions,
            'count': len(suggestions)
        })


# Phase 2: Proactive Intelligence API Endpoints
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsTenantMember])
def send_due_notifications(request):
    """
    Send all due notifications for the tenant.
    Typically called by a scheduled task (cron/Celery).
    """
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
    
    notification_service = NotificationService(tenant)
    result = notification_service.send_due_notifications()
    
    return Response(result)


@api_view(['POST'])
@permission_classes([IsAuthenticated, IsTenantMember])
def schedule_daily_summary(request):
    """
    Schedule a daily summary notification.
    
    POST body:
    {
        "summary_time": "08:00"  # Time in HH:MM format
    }
    """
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
    
    summary_time_str = request.data.get('summary_time', '08:00')
    try:
        from datetime import datetime
        summary_time = datetime.strptime(summary_time_str, '%H:%M').time()
    except ValueError:
        return Response(
            {'error': 'Invalid time format. Use HH:MM (e.g., "08:00")'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    
    summary_service = DailySummaryService(tenant)
    notification = summary_service.schedule_daily_summary(summary_time)
    
    return Response({
        'success': True,
        'notification_id': str(notification.id),
        'scheduled_time': notification.scheduled_time.isoformat(),
        'message': 'Daily summary scheduled successfully'
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated, IsTenantMember])
def auto_block_focus_time(request):
    """
    Analyze calendar and automatically block focus time.
    """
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
    
    focus_service = FocusTimeService(tenant)
    result = focus_service.analyze_and_block_focus_time()
    
    return Response(result)


@api_view(['GET'])
@permission_classes([IsAuthenticated, IsTenantMember])
def suggest_optimal_times(request):
    """
    Get optimal time suggestions for meetings.
    
    Query params:
    - duration_minutes: Meeting duration (default: 30)
    - days_ahead: How many days ahead to look (default: 7)
    """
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
    
    # Bounded: each day ahead costs several queries per 30-minute slot.
    duration_minutes = _bounded_int_param(request, 'duration_minutes', 30, 15, 480)
    days_ahead = _bounded_int_param(request, 'days_ahead', 7, 1, 30)
    
    optimal_service = OptimalTimeService(tenant)
    suggestions = optimal_service.suggest_optimal_times(duration_minutes, days_ahead)
    
    return Response({
        'suggestions': suggestions,
        'count': len(suggestions)
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated, IsTenantMember])
def schedule_wellness_reminders(request):
    """
    Analyze upcoming meetings and schedule wellness reminders.
    """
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
    
    wellness_service = WellnessService(tenant)
    result = wellness_service.analyze_and_schedule_wellness_reminders()
    
    return Response(result)


class CalendarEventsView(APIView):
    """
    Get calendar events from database and optionally sync with Google Calendar.
    """
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get(self, request):
        """
        Return calendar events.
        
        Query params:
        - upcoming: true/false - only show future events
        - limit: int - max number of events to return
        - sync: true/false - sync with Google Calendar before returning
        """
        # Get tenant from request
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
                        status=status.HTTP_404_NOT_FOUND
                    )
        
        if not tenant:
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user:
                tenant = tenant_user.tenant
        
        if not tenant:
            return Response(
                {'error': 'Tenant not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get query parameters
        upcoming = request.query_params.get('upcoming', 'false').lower() == 'true'
        limit = _bounded_int_param(request, 'limit', 10, 1, 100)
        sync_google = request.query_params.get('sync', 'false').lower() == 'true'
        
        # Optionally sync with connected calendars (Google and/or Outlook)
        if sync_google:
            try:
                self._sync_google_calendar(tenant)
            except Exception as e:
                logger.warning(f"Failed to sync Google Calendar for tenant {tenant.slug}: {e}")
            try:
                self._sync_outlook_calendar(tenant)
            except Exception as e:
                logger.warning(f"Failed to sync Outlook Calendar for tenant {tenant.slug}: {e}")
        
        # Query calendar events from database
        now = timezone.now()
        queryset = CalendarEvent.objects.filter(tenant=tenant)
        
        if upcoming:
            queryset = queryset.filter(
                start_at__gte=now,
                status=CalendarEvent.STATUS_SCHEDULED
            )
        
        # Order by start time and limit
        queryset = queryset.order_by('start_at')[:limit]
        
        # Format events for frontend
        events = []
        for event in queryset:
            # Get attendee summary
            attendee_count = len(event.attendees) if event.attendees else 0
            attendee_summary = f"{attendee_count} attendee{'s' if attendee_count != 1 else ''}"
            
            # Extract participant emails
            participants = []
            if event.attendees and isinstance(event.attendees, list):
                for attendee in event.attendees:
                    if isinstance(attendee, dict):
                        email = attendee.get('email', '')
                        if email:
                            participants.append(email)
                    elif isinstance(attendee, str):
                        participants.append(attendee)
            
            events.append({
                'id': str(event.id),
                'title': event.title,
                'start_time': event.start_at.isoformat(),
                'end_time': event.end_at.isoformat(),
                'participants': participants,
                'attendee_summary': attendee_summary,
                'location': event.location or '',
                'description': event.description or '',
                'status': event.status,
            })
        
        logger.info(f"Returning {len(events)} calendar events for tenant {tenant.slug}")
        return Response(events)
    
    def _sync_google_calendar(self, tenant):
        """
        Sync events from Google Calendar to local database.
        
        Args:
            tenant: Tenant instance
        """
        from .google_oauth import GoogleOAuthService
        
        # Check if Google Calendar is connected
        connection = ServiceConnection.objects.filter(
            tenant=tenant,
            service_type='google_calendar',
            is_active=True
        ).first()
        
        if not connection:
            logger.info(f"No Google Calendar connection for tenant {tenant.slug}")
            return
        
        try:
            oauth_service = GoogleOAuthService()
            calendar_service = oauth_service.get_calendar_service(connection)
            calendar_id = oauth_service.get_calendar_id(connection)
            
            # Fetch upcoming events from Google Calendar
            now = timezone.now()
            time_min = now.isoformat()
            time_max = (now + timedelta(days=30)).isoformat()  # Next 30 days
            
            events_result = calendar_service.events().list(
                calendarId=calendar_id,
                timeMin=time_min,
                timeMax=time_max,
                maxResults=50,
                singleEvents=True,
                orderBy='startTime'
            ).execute()
            
            google_events = events_result.get('items', [])
            synced_count = 0
            
            for google_event in google_events:
                # Parse event data
                event_id = google_event['id']
                title = google_event.get('summary', 'Untitled Event')
                description = google_event.get('description', '')
                location = google_event.get('location', '')
                
                # Parse start/end times
                start = google_event['start'].get('dateTime', google_event['start'].get('date'))
                end = google_event['end'].get('dateTime', google_event['end'].get('date'))
                
                # Convert to datetime
                from dateutil import parser
                start_dt = parser.isoparse(start)
                end_dt = parser.isoparse(end)
                
                # Make timezone-aware if needed
                if timezone.is_naive(start_dt):
                    start_dt = timezone.make_aware(start_dt)
                if timezone.is_naive(end_dt):
                    end_dt = timezone.make_aware(end_dt)
                
                # Extract attendees
                attendees = []
                for attendee in google_event.get('attendees', []):
                    attendees.append({
                        'email': attendee.get('email', ''),
                        'name': attendee.get('displayName', ''),
                        'response_status': attendee.get('responseStatus', 'needsAction')
                    })
                
                # Create or update event in database
                event, created = CalendarEvent.objects.update_or_create(
                    tenant=tenant,
                    external_id=event_id,
                    defaults={
                        'title': title,
                        'description': description,
                        'location': location,
                        'start_at': start_dt,
                        'end_at': end_dt,
                        'attendees': attendees,
                        'status': CalendarEvent.STATUS_SCHEDULED,
                        'organizer_email': google_event.get('organizer', {}).get('email', ''),
                    }
                )
                
                if created:
                    synced_count += 1
            
            logger.info(f"Synced {synced_count} new events from Google Calendar for tenant {tenant.slug}")
            
        except Exception as e:
            logger.error(f"Error syncing Google Calendar for tenant {tenant.slug}: {e}", exc_info=True)
            raise

    def _sync_outlook_calendar(self, tenant):
        """Sync events from Microsoft Outlook (Graph) to local database."""
        from .microsoft_oauth import MicrosoftOAuthService
        from dateutil import parser as dateutil_parser

        connection = ServiceConnection.objects.filter(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_OUTLOOK_CALENDAR,
            is_active=True,
        ).first()

        if not connection:
            logger.info(f"No Outlook Calendar connection for tenant {tenant.slug}")
            return

        try:
            oauth_service = MicrosoftOAuthService()
            client = oauth_service.get_calendar_service(connection)
            cal_id = oauth_service.get_calendar_id(connection) or None

            now = timezone.now()
            time_max = now + timedelta(days=30)
            outlook_events = client.list_events(now, time_max, calendar_id=cal_id)
            synced_count = 0

            for ev in outlook_events:
                event_id = ev.get('id')
                if not event_id:
                    continue
                title = ev.get('subject') or 'Untitled Event'
                description = ev.get('bodyPreview') or ''
                loc = ev.get('location') or {}
                location = loc.get('displayName', '') if isinstance(loc, dict) else str(loc)

                start_info = ev.get('start') or {}
                end_info = ev.get('end') or {}
                start_str = start_info.get('dateTime') or start_info.get('date')
                end_str = end_info.get('dateTime') or end_info.get('date')
                if not start_str or not end_str:
                    continue

                start_dt = dateutil_parser.isoparse(start_str)
                end_dt = dateutil_parser.isoparse(end_str)
                if timezone.is_naive(start_dt):
                    start_dt = timezone.make_aware(start_dt)
                if timezone.is_naive(end_dt):
                    end_dt = timezone.make_aware(end_dt)

                attendees = []
                for att in ev.get('attendees') or []:
                    email_info = att.get('emailAddress') or {}
                    attendees.append({
                        'email': email_info.get('address', ''),
                        'name': email_info.get('name', ''),
                        'response_status': att.get('status', {}).get('response', 'none'),
                    })

                organizer = ev.get('organizer') or {}
                organizer_email = (organizer.get('emailAddress') or {}).get('address', '')

                _, created = CalendarEvent.objects.update_or_create(
                    tenant=tenant,
                    external_id=event_id,
                    defaults={
                        'title': title,
                        'description': description,
                        'location': location,
                        'start_at': start_dt,
                        'end_at': end_dt,
                        'attendees': attendees,
                        'status': CalendarEvent.STATUS_SCHEDULED,
                        'organizer_email': organizer_email,
                        'metadata': {'source': 'outlook_calendar'},
                    },
                )
                if created:
                    synced_count += 1

            logger.info(f"Synced {synced_count} new events from Outlook Calendar for tenant {tenant.slug}")
        except Exception as e:
            logger.error(f"Error syncing Outlook Calendar for tenant {tenant.slug}: {e}", exc_info=True)
            raise
