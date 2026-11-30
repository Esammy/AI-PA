import uuid
import logging
from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.views.generic import TemplateView
from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django_ratelimit.decorators import ratelimit
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
import httpx

from core.supabase import get_supabase_client, get_supabase_admin_client
from core.exceptions import (
    InvalidCredentialsError,
    SupabaseConnectionError,
    AuthenticationError,
)
from tenancy.models import Tenant, TenantUser

logger = logging.getLogger(__name__)


def _orphan_tenant_for_signup(tenant_external_id, email):
    """
    Return the tenant named in a user's signup metadata only if it is safe to
    attach that user to it as OWNER.

    user_metadata is writable by the user (it can be set at signup directly
    against Supabase with the public anon key), so its tenant_id must not be
    trusted on its own. Only recover the "signup created the tenant but not
    the TenantUser" case: the tenant must have no members yet and its
    primary_contact_email must be the signing-in user's email.
    """
    if not tenant_external_id or not email:
        return None
    tenant = Tenant.objects.by_external_id(tenant_external_id).first()
    if not tenant:
        return None
    if (tenant.primary_contact_email or '').strip().lower() != email.strip().lower():
        return None
    if TenantUser.objects.filter(tenant=tenant).exists():
        return None
    return tenant

from .serializers import (
    DeleteUserSerializer,
    RefreshSessionSerializer,
    SignInSerializer,
    SignOutSerializer,
    SignUpSerializer,
    ResetPasswordSerializer,
    UpdateUserSerializer,
    VerifyOtpSerializer,
)


@method_decorator(csrf_exempt, name='dispatch')
class SignUpView(APIView):
    authentication_classes = []
    permission_classes = []

    @method_decorator(ratelimit(key='ip', rate='50/h', method='POST', block=True))
    def post(self, request):
        """
        Sign up a new user with proper transaction management.
        
        Order of operations (to handle failures gracefully):
        1. Validate input
        2. Create Supabase auth user FIRST (external, can't rollback)
        3. Create tenant and tenant_user in transaction (can rollback)
        4. If step 3 fails, attempt to cleanup Supabase user
        """
        logger.info(f"[SignUpView] POST request received. Data keys: {list(request.data.keys())}")
        logger.info(f"[SignUpView] Request method: {request.method}, Path: {request.path}")
        
        serializer = SignUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        supabase_admin = get_supabase_admin_client()
        payload = serializer.validated_data
        user_metadata = payload.pop('metadata', {}) or {}
        full_name = (payload.pop('full_name', '') or '').strip()
        company_name = (payload.pop('company_name', '') or '').strip()
        desired_slug = (payload.pop('desired_slug', '') or '').strip()
        phone_number = (payload.pop('phone_number', '') or '').strip()
        legacy_metadata_slug = (user_metadata.pop('desired_slug', '') or '').strip()
        email = payload['email']

        desired_slug = Tenant.sanitize_slug(desired_slug or legacy_metadata_slug)

        if full_name:
            user_metadata.setdefault('full_name', full_name)
        if company_name:
            user_metadata.setdefault('company_name', company_name)

        # Prepare tenant data
        tenant_external_id = str(uuid.uuid4())
        slug_source = desired_slug or company_name or user_metadata.get('full_name') or email.split('@')[0]
        slug_value = Tenant.generate_unique_slug(slug_source)
        
        user_metadata['tenant_id'] = tenant_external_id
        user_metadata['desired_slug'] = slug_value

        # Step 1: Create Supabase auth user FIRST (external API, can't rollback)
        try:
            response = supabase.auth.sign_up(
                {
                    'email': email,
                    'password': payload['password'],
                    'options': {'data': user_metadata},
                }
            )
            
            if not response.user:
                return Response(
                    {'error': 'Failed to create auth user'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
            
            auth_user_id = uuid.UUID(response.user.id)
            
        except Exception as e:
            logger.error(f"Supabase signup error: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to create auth user', 'detail': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        # Step 2: Create tenant and tenant_user in transaction (can rollback)
        try:
            with transaction.atomic():
                tenant = Tenant.objects.create(
                    external_id=tenant_external_id,
                    name=company_name or user_metadata.get('company_name') or email.split('@')[0].title(),
                    slug=slug_value,
                    primary_contact_email=email,
                )

                TenantUser.objects.create(
                    tenant=tenant,
                    auth_user_id=auth_user_id,
                    email=email,
                    full_name=user_metadata.get('full_name', ''),
                    role=TenantUser.ROLE_OWNER,
                    is_active=True,
                    phone_number=phone_number,
                )
                
        except Exception as e:
            # Rollback succeeded, now cleanup Supabase user
            logger.error(f"Failed to create tenant/tenant_user: {e}", exc_info=True)
            
            # Attempt to cleanup Supabase user
            try:
                supabase_admin.auth.admin.delete_user(str(auth_user_id))
                logger.info(f"Cleaned up Supabase user {auth_user_id} after tenant creation failure")
            except Exception as cleanup_error:
                logger.error(f"Failed to cleanup Supabase user {auth_user_id}: {cleanup_error}")
            
            return Response(
                {'error': 'Failed to create tenant'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        # Success! Return response
        booking_url = tenant.get_booking_url(request=request)
        boss_url = tenant.get_boss_url(request=request)

        return Response(
            {
                'user': response.user.model_dump() if response.user else None,
                'session': response.session.model_dump() if response.session else None,
                'tenant_id': tenant_external_id,
                'tenant_slug': tenant.slug,
                'booking_url': booking_url,
                'boss_url': boss_url,
            },
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_exempt, name='dispatch')
class SignInView(APIView):
    authentication_classes = []
    permission_classes = []

    @method_decorator(ratelimit(key='ip', rate='50/h', method='POST', block=True))
    def post(self, request):
        logger.info(f"[SignInView] POST request received. Data keys: {list(request.data.keys())}")
        logger.info(f"[SignInView] Request method: {request.method}, Path: {request.path}")
        serializer = SignInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            supabase = get_supabase_client()
            # Add timeout and better error handling for network issues
            res = supabase.auth.sign_in_with_password(serializer.validated_data)

            session = res.session.model_dump()
            user_data = res.user.model_dump()
            
            # Get tenant slug from TenantUser if user exists
            tenant_slug = None
            tenant_name = None
            tenant_id = None
            if res.user:
                try:
                    auth_user_id = uuid.UUID(res.user.id)
                    tenant_user = TenantUser.objects.filter(auth_user_id=auth_user_id).select_related('tenant').first()
                    if tenant_user:
                        tenant_slug = tenant_user.tenant.slug
                        tenant_name = tenant_user.tenant.name
                        tenant_id = str(tenant_user.tenant.external_id)
                    else:
                        # Fallback: Try to get tenant_slug from user metadata
                        # This can happen if TenantUser wasn't created yet (e.g., after email verification)
                        user_metadata = res.user.user_metadata or {}
                        desired_slug = user_metadata.get('desired_slug')
                        tenant_external_id = user_metadata.get('tenant_id')
                        
                        if tenant_external_id:
                            try:
                                tenant = _orphan_tenant_for_signup(tenant_external_id, res.user.email)
                                if tenant:
                                    tenant_slug = tenant.slug
                                    tenant_name = tenant.name
                                    tenant_id = str(tenant.external_id)
                                    
                                    # Create TenantUser if it doesn't exist (sync issue fix)
                                    TenantUser.objects.get_or_create(
                                        auth_user_id=auth_user_id,
                                        defaults={
                                            'tenant': tenant,
                                            'email': res.user.email or '',
                                            'full_name': user_metadata.get('full_name', ''),
                                            'role': TenantUser.ROLE_OWNER,
                                            'is_active': True,
                                        }
                                    )
                            except Exception as e:
                                logger.warning(f"Could not resolve tenant from metadata: {e}")
                except (ValueError, Exception) as e:
                    logger.warning(f"Error resolving tenant for user {res.user.id}: {e}")
                    pass
            
            response = Response({
                'access_token': session['access_token'],
                'refresh_token': session['refresh_token'],
                'token_type': session['token_type'],
                'expires_at': session['expires_at'],
                'user': user_data,
                'tenant_slug': tenant_slug,
            })
            # Set access_token as HttpOnly, Secure cookie for SSR/API
            response.set_cookie(
                'access_token',
                session['access_token'],
                httponly=True,
                secure=not settings.DEBUG,
                samesite='Lax',
                domain=settings.SESSION_COOKIE_DOMAIN or None,
                max_age=7*24*60*60,  # 1 week
            )
            # Log cookie attributes for debugging production cookie/domain issues
            try:
                logger.info(
                    f"[SignInView] Set access_token cookie domain={settings.SESSION_COOKIE_DOMAIN!r} secure={not settings.DEBUG} host={request.get_host()!r} samesite='Lax' httponly=True"
                )
            except Exception as _:
                logger.info("[SignInView] Set access_token cookie (failed to log host)")
            return response
        except httpx.ConnectError as e:
            logger.error(f"Supabase connection error: {e}", exc_info=True)
            return Response(
                {
                    'error': 'Unable to connect to authentication service',
                    'detail': 'SUPABASE_URL may be incorrect or service is down'
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        except httpx.TimeoutException as e:
            logger.error(f"Supabase timeout: {e}", exc_info=True)
            return Response(
                {'error': 'Authentication service timeout', 'detail': 'Please try again'},
                status=status.HTTP_504_GATEWAY_TIMEOUT
            )
        except Exception as e:
            logger.error(f"Sign in error: {e}", exc_info=True)
            error_msg = str(e).lower()
            
            # Check for specific error types
            if 'invalid login credentials' in error_msg or 'invalid' in error_msg:
                return Response(
                    {'error': 'Invalid email or password'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            elif 'user not found' in error_msg:
                return Response(
                    {'error': 'User not found'},
                    status=status.HTTP_404_NOT_FOUND
                )
            else:
                return Response(
                    {'error': 'Authentication failed'},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )


@method_decorator(csrf_exempt, name='dispatch')
class SignOutView(APIView):
    """
    Sign out endpoint.
    
    Supports two methods:
    - Method 1: Use access_token (primary method)
    - Method 2: Use refresh_token (fallback)
      - Useful if access_token is expired
      - Refreshes the session first, then signs out
    
    After signout:
    - All tokens (access_token and refresh_token) become invalid
    - User must sign in again to get new tokens
    - No tenant data is affected - only the session is revoked
    """

    # Allow both authenticated and unauthenticated requests
    authentication_classes = []  # Optional - will extract token manually
    permission_classes = []

    def post(self, request):
        serializer = SignOutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        refresh_token = serializer.validated_data.get('refresh_token')
        auth_header = request.headers.get('Authorization', '')
        access_token = None
        if auth_header.startswith('Bearer '):
            access_token = auth_header.split(' ', 1)[1].strip()

        # Method 1: Use access_token (primary method)
        if access_token:
            try:
                supabase_admin = get_supabase_admin_client()
                supabase_admin.auth.admin.sign_out(access_token, scope='global')
                response = Response({'message': 'Successfully signed out'}, status=status.HTTP_200_OK)
                # Clear access_token cookie
                response.delete_cookie('access_token', domain=settings.SESSION_COOKIE_DOMAIN or None)
                return response
            except Exception as e:
                logger.warning(f"Sign out with access token failed: {e}")
                if not refresh_token:
                    response = Response({'detail': 'Failed to sign out with access token'}, status=status.HTTP_400_BAD_REQUEST)
                    response.delete_cookie('access_token', domain=settings.SESSION_COOKIE_DOMAIN or None)
                    return response
                # Otherwise, fall through to refresh_token method

        # Method 2: Use refresh_token (fallback)
        if refresh_token:
            try:
                supabase = get_supabase_client()
                session_response = supabase.auth.refresh_session(refresh_token)
                if session_response and session_response.session:
                    refreshed_access_token = session_response.session.access_token
                    supabase_admin = get_supabase_admin_client()
                    supabase_admin.auth.admin.sign_out(refreshed_access_token, scope='global')
                    response = Response({'message': 'Successfully signed out'}, status=status.HTTP_200_OK)
                    response.delete_cookie('access_token', domain=settings.SESSION_COOKIE_DOMAIN or None)
                    return response
            except Exception as e:
                logger.warning(f"Sign out with refresh token failed: {e}")
                response = Response({'detail': 'Failed to sign out with refresh token'}, status=status.HTTP_400_BAD_REQUEST)
                response.delete_cookie('access_token', domain=settings.SESSION_COOKIE_DOMAIN or None)
                return response

        # No valid token provided
        response = Response({'detail': 'Please provide either an access_token in Authorization header or a refresh_token in request body'}, status=status.HTTP_400_BAD_REQUEST)
        response.delete_cookie('access_token', domain=settings.SESSION_COOKIE_DOMAIN or None)
        return response


@method_decorator(csrf_exempt, name='dispatch')
class RefreshSessionView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        serializer = RefreshSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        try:
            response = supabase.auth.refresh_session(serializer.validated_data['refresh_token'])
        except Exception:
            return Response({'detail': 'Invalid refresh token'}, status=status.HTTP_400_BAD_REQUEST)

        if not response.session:
            return Response({'detail': 'Invalid refresh token'}, status=status.HTTP_400_BAD_REQUEST)

        session = response.session.model_dump()
        return Response(
            {
                'access_token': session['access_token'],
                'refresh_token': session['refresh_token'],
                'token_type': session['token_type'],
                'expires_at': session['expires_at'],
                'user': response.user.model_dump(),
            }
        )


@method_decorator(csrf_exempt, name='dispatch')
class ResetPasswordView(APIView):
    """
    Triggers Supabase password-recovery email.
    """

    authentication_classes = []
    permission_classes = []

    @method_decorator(ratelimit(key='ip', rate='3/h', method='POST'))
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        supabase.auth.reset_password_email(serializer.validated_data['email'])

        return Response(status=status.HTTP_202_ACCEPTED)


@method_decorator(csrf_exempt, name='dispatch')
class VerifyOtpView(APIView):
    """
    Handles confirmation links (signup or recovery).
    Frontend should post the email + token from the link.
    
    For signup confirmations, ensures TenantUser is created if it doesn't exist.
    """

    authentication_classes = []
    permission_classes = []

    @transaction.atomic
    def post(self, request):
        serializer = VerifyOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        try:
            res = supabase.auth.verify_otp(serializer.validated_data)
        except Exception as e:
            logger.info(f"OTP verification failed: {e}")
            return Response(
                {'error': 'Invalid or expired verification code'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # If this is a signup confirmation and we have a user, ensure TenantUser exists
        if res.user and serializer.validated_data.get('type') == 'signup':
            auth_user_id = uuid.UUID(res.user.id)
            user_metadata = res.user.user_metadata or {}
            tenant_id = user_metadata.get('tenant_id')
            
            # Check if TenantUser already exists
            if not TenantUser.objects.filter(auth_user_id=auth_user_id).exists() and tenant_id:
                tenant = _orphan_tenant_for_signup(tenant_id, res.user.email)
                if tenant:
                    TenantUser.objects.create(
                        tenant=tenant,
                        auth_user_id=auth_user_id,
                        email=res.user.email or serializer.validated_data['email'],
                        full_name=user_metadata.get('full_name', ''),
                        role=TenantUser.ROLE_OWNER,
                        is_active=True,
                    )

        session = res.session.model_dump() if res.session else None
        return Response(
            {
                'user': res.user.model_dump() if res.user else None,
                'session': session,
            }
        )


class UserView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        serializer = UpdateUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_claims = getattr(request.user, 'claims', {})
        user_id = user_claims.get('sub') or user_claims.get('user_id')
        if not user_id:
            return Response({'detail': 'Unable to resolve user id from token'}, status=status.HTTP_400_BAD_REQUEST)

        attributes = {}
        if 'email' in serializer.validated_data:
            attributes['email'] = serializer.validated_data['email']
        if 'password' in serializer.validated_data:
            attributes['password'] = serializer.validated_data['password']
        if 'metadata' in serializer.validated_data:
            attributes['user_metadata'] = serializer.validated_data['metadata']
        if 'phone' in serializer.validated_data:
            attributes['phone'] = serializer.validated_data['phone']

        supabase_admin = get_supabase_admin_client()
        try:
            response = supabase_admin.auth.admin.update_user_by_id(user_id, attributes)
        except Exception:
            return Response({'detail': 'Failed to update user'}, status=status.HTTP_400_BAD_REQUEST)

        # Update TenantUser.phone_number for WhatsApp integration
        if 'phone_number' in serializer.validated_data:
            try:
                tenant_user = TenantUser.objects.get(auth_user_id=uuid.UUID(user_id), is_active=True)
                tenant_user.phone_number = (serializer.validated_data['phone_number'] or '').strip()
                tenant_user.save()
            except TenantUser.DoesNotExist:
                pass  # User may not have tenant_user in some edge cases

        return Response({'user': response.user.model_dump()})

    def delete(self, request):
        serializer = DeleteUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_claims = getattr(request.user, 'claims', {})
        user_id = user_claims.get('sub') or user_claims.get('user_id')
        if not user_id:
            return Response({'detail': 'Unable to resolve user id from token'}, status=status.HTTP_400_BAD_REQUEST)

        supabase_admin = get_supabase_admin_client()
        try:
            supabase_admin.auth.admin.delete_user(
                user_id,
                should_soft_delete=not serializer.validated_data.get('hard_delete', False),
            )
        except Exception:
            return Response({'detail': 'Failed to delete user'}, status=status.HTTP_400_BAD_REQUEST)

        return Response(status=status.HTTP_204_NO_CONTENT)


# ============================================================================
# Phase 5: Login and Signup Page Views
# ============================================================================

class LoginPageView(TemplateView):
    """
    Login page for authentication.
    
    Works on both main site and tenant subdomains.
    After login, redirects to the 'next' parameter or tenant's boss chat page.
    """
    template_name = 'auth_accounts/login.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        
        # Get redirect URL from 'next' parameter
        next_url = self.request.GET.get('next', '')
        if not next_url and tenant:
            # Default to app dashboard if on tenant subdomain
            next_url = '/app/dashboard/'
        elif not next_url:
            # On main site, default to dashboard instead of login to avoid redirect loops
            next_url = '/app/dashboard/'
        
        context.update({
            'tenant': tenant,
            'tenant_name': tenant.name if tenant else None,
            'next_url': next_url,
            'api_endpoint': '/api/v1/auth/signin/',
        })
        return context


class SignupPageView(TemplateView):
    """
    Signup page for new user registration.
    
    Works on both main site and tenant subdomains.
    After signup, redirects to login or directly to boss chat if auto-login is enabled.
    """
    template_name = 'auth_accounts/signup.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tenant = getattr(self.request, 'tenant', None)
        platform_domain = getattr(settings, 'PLATFORM_DOMAIN', 'localhost').lstrip('.')
        
        context.update({
            'tenant': tenant,
            'tenant_name': tenant.name if tenant else None,
            'api_endpoint': '/api/v1/auth/signup/',
            'login_url': '/login/',
            'slug_check_endpoint': reverse('tenancy:check-slug'),
            'platform_domain': platform_domain or 'localhost',
            'max_slug_length': Tenant.MAX_SLUG_LENGTH,
        })
        return context