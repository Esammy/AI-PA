import uuid
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.supabase import get_supabase_client
from tenancy.models import Tenant, TenantUser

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


class SignUpView(APIView):
    authentication_classes = []
    permission_classes = []

    @transaction.atomic
    def post(self, request):
        serializer = SignUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        payload = serializer.validated_data
        user_metadata = payload.pop('metadata', {})
        email = payload['email']

        # Create tenant first
        tenant_external_id = str(uuid.uuid4())
        desired_slug = user_metadata.pop('desired_slug', None)
        slug_source = desired_slug or user_metadata.get('company_name') or email.split('@')[0]
        slug_value = Tenant.generate_unique_slug(slug_source)
        tenant = Tenant.objects.create(
            external_id=tenant_external_id,
            name=user_metadata.get('company_name', email.split('@')[0].title()),
            slug=slug_value,
            primary_contact_email=email,
        )

        # Store tenant_id in user metadata so it's included in JWT
        user_metadata['tenant_id'] = tenant_external_id

        # Create Supabase auth user with tenant_id in metadata
        response = supabase.auth.sign_up(
            {
                'email': email,
                'password': payload['password'],
                'options': {'data': user_metadata},
            }
        )

        # Create TenantUser record linking Supabase user to tenant
        if response.user:
            auth_user_id = uuid.UUID(response.user.id)
            TenantUser.objects.create(
                tenant=tenant,
                auth_user_id=auth_user_id,
                email=email,
                full_name=user_metadata.get('full_name', ''),
                role=TenantUser.ROLE_OWNER,  # First user is owner
                is_active=True,
            )

        # response.session is None if email confirmation is required
        return Response(
            {
                'user': response.user.model_dump() if response.user else None,
                'session': response.session.model_dump() if response.session else None,
                'tenant_id': tenant_external_id,
            },
            status=status.HTTP_201_CREATED,
        )


class SignInView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        serializer = SignInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        res = supabase.auth.sign_in_with_password(serializer.validated_data)

        session = res.session.model_dump()
        return Response(
            {
                'access_token': session['access_token'],
                'refresh_token': session['refresh_token'],
                'token_type': session['token_type'],
                'expires_at': session['expires_at'],
                'user': res.user.model_dump(),
            }
        )


class SignOutView(APIView):
    """
    Signs out the current user session.
    
    How it works:
    1. **Primary method (recommended)**: Send request with `Authorization: Bearer <access_token>` header
       - Uses Supabase admin API to revoke the session globally
       - Invalidates all tokens for the user
       
    2. **Alternative method**: Send `refresh_token` in request body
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

        supabase = get_supabase_client()
        refresh_token = serializer.validated_data.get('refresh_token')
        
        # Extract access_token from Authorization header
        auth_header = request.headers.get('Authorization', '')
        access_token = None
        if auth_header.startswith('Bearer '):
            access_token = auth_header.split(' ', 1)[1].strip()

        # Method 1: Use access_token (primary method - most common)
        if access_token:
            try:
                # Use admin API to sign out globally
                # This revokes all sessions for the user
                supabase.auth.admin.sign_out(access_token, scope='global')
                return Response(
                    {'message': 'Successfully signed out'},
                    status=status.HTTP_200_OK,
                )
            except Exception as e:
                # If access_token method fails and no refresh_token provided, return error
                if not refresh_token:
                    return Response(
                        {'detail': f'Failed to sign out with access token: {str(e)}'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                # Otherwise, fall through to refresh_token method

        # Method 2: Use refresh_token (fallback for expired access_tokens)
        if refresh_token:
            try:
                # Refresh the session to get a valid access_token
                session_response = supabase.auth.refresh_session(refresh_token)
                if session_response and session_response.session:
                    # Now sign out using the refreshed access_token
                    refreshed_access_token = session_response.session.access_token
                    supabase.auth.admin.sign_out(refreshed_access_token, scope='global')
                    return Response(
                        {'message': 'Successfully signed out'},
                        status=status.HTTP_200_OK,
                    )
            except Exception as e:
                return Response(
                    {'detail': f'Failed to sign out with refresh token: {str(e)}'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # No valid token provided
        return Response(
            {'detail': 'Please provide either an access_token in Authorization header or a refresh_token in request body'},
            status=status.HTTP_400_BAD_REQUEST,
        )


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


class ResetPasswordView(APIView):
    """
    Triggers Supabase password-recovery email.
    """

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        supabase.auth.reset_password_email(serializer.validated_data['email'])

        return Response(status=status.HTTP_202_ACCEPTED)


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
        res = supabase.auth.verify_otp(serializer.validated_data)

        # If this is a signup confirmation and we have a user, ensure TenantUser exists
        if res.user and serializer.validated_data.get('type') == 'signup':
            auth_user_id = uuid.UUID(res.user.id)
            user_metadata = res.user.user_metadata or {}
            tenant_id = user_metadata.get('tenant_id')
            
            # Check if TenantUser already exists
            if not TenantUser.objects.filter(auth_user_id=auth_user_id).exists() and tenant_id:
                try:
                    tenant = Tenant.objects.by_external_id(tenant_id).get()
                    TenantUser.objects.create(
                        tenant=tenant,
                        auth_user_id=auth_user_id,
                        email=res.user.email or serializer.validated_data['email'],
                        full_name=user_metadata.get('full_name', ''),
                        role=TenantUser.ROLE_OWNER,
                        is_active=True,
                    )
                except Tenant.DoesNotExist:
                    pass  # Tenant should have been created during signup

        session = res.session.model_dump() if res.session else None
        return Response(
            {
                'user': res.user.model_dump(),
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

        supabase = get_supabase_client()
        try:
            response = supabase.auth.admin.update_user_by_id(user_id, attributes)
        except Exception:
            return Response({'detail': 'Failed to update user'}, status=status.HTTP_400_BAD_REQUEST)

        return Response({'user': response.user.model_dump()})

    def delete(self, request):
        serializer = DeleteUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_claims = getattr(request.user, 'claims', {})
        user_id = user_claims.get('sub') or user_claims.get('user_id')
        if not user_id:
            return Response({'detail': 'Unable to resolve user id from token'}, status=status.HTTP_400_BAD_REQUEST)

        supabase = get_supabase_client()
        try:
            supabase.auth.admin.delete_user(
                user_id,
                should_soft_delete=not serializer.validated_data.get('hard_delete', False),
            )
        except Exception:
            return Response({'detail': 'Failed to delete user'}, status=status.HTTP_400_BAD_REQUEST)

        return Response(status=status.HTTP_204_NO_CONTENT)