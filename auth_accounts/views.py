from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.supabase import get_supabase_client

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

    def post(self, request):
        serializer = SignUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        payload = serializer.validated_data
        metadata = payload.pop('metadata', {})

        response = supabase.auth.sign_up(
            {
                'email': payload['email'],
                'password': payload['password'],
                'options': {'data': metadata},
            }
        )

        # response.session is None if email confirmation is required
        return Response(
            {
                'user': response.user.model_dump(),
                'session': response.session.model_dump() if response.session else None,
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
    Supabase requires the refresh_token to revoke a session.
    """

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        serializer = SignOutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        refresh_token = serializer.validated_data.get('refresh_token')
        auth_header = request.headers.get('Authorization', '')
        access_token = None
        if auth_header.startswith('Bearer '):
            access_token = auth_header.split(' ', 1)[1].strip()

        success = False

        if access_token:
            try:
                supabase.auth.admin.sign_out(access_token, scope='global')
                success = True
            except Exception:
                success = False

        if not success and refresh_token:
            try:
                response = supabase.auth.refresh_session(refresh_token)
            except Exception:
                response = None
            if response and response.session:
                supabase.auth.sign_out()
                success = True

        if not success:
            return Response(
                {'detail': 'Invalid token provided'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(status=status.HTTP_204_NO_CONTENT)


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
    """

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        serializer = VerifyOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        supabase = get_supabase_client()
        res = supabase.auth.verify_otp(serializer.validated_data)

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