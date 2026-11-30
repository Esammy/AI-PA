# ai_assistant/core/authentication.py
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

import httpx
from django.conf import settings
from django.core.cache import cache
from jose import jwt
from jose.exceptions import JWTError
from rest_framework import authentication, exceptions


if TYPE_CHECKING:  # pragma: no cover
    from ai_assistant.tenancy.models import Tenant


@dataclass
class SupabaseUser:
    claims: dict
    tenant_id: Optional[str] = None
    tenant: "Tenant | None" = None

    @property
    def is_authenticated(self) -> bool:
        return True

    def __getattr__(self, item):
        try:
            return self.claims[item]
        except KeyError as exc:
            raise AttributeError(item) from exc


class SupabaseJWTAuthentication(authentication.BaseAuthentication):
    keyword = 'Bearer'
    header = 'HTTP_AUTHORIZATION'

    def authenticate(self, request):
        auth_header = request.META.get(self.header, '')
        prefix, token = self._split_header(auth_header)
        if not token:
            return None

        payload = self._decode_jwt(token)
        
        # Extract user.id from JWT (Supabase user UUID)
        user_id = payload.get('sub') or payload.get('user_id')
        if not user_id:
            raise exceptions.AuthenticationFailed('JWT token missing user ID')
        
        # Tenant hint from server-controlled claims only. user_metadata is
        # writable by the user themselves (supabase.auth.update_user), so it
        # must never decide which tenant a request acts on. app_metadata can
        # only be set with the service-role key.
        app_metadata = payload.get('app_metadata', {}) or {}
        tenant_id = app_metadata.get('tenant_id') or payload.get(settings.SUPABASE_CONFIG['tenant_claim'])
        
        # Query PostgreSQL for TenantUser by auth_user_id
        # This links the Supabase auth user to the PostgreSQL tenant data
        import uuid
        from tenancy.models import TenantUser
        
        try:
            auth_user_id = uuid.UUID(user_id)
            tenant_user = TenantUser.objects.filter(
                auth_user_id=auth_user_id
            ).select_related('tenant').first()
            
            if tenant_user:
                # Use tenant_id from TenantUser if available (more reliable)
                if tenant_user.tenant:
                    tenant_id = tenant_user.tenant.external_id
                    request.tenant_user = tenant_user
        except (ValueError, TypeError) as e:
            # Invalid UUID format - log but continue
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(f"Invalid user_id in JWT: {user_id}, error: {e}")
        except Exception as e:
            # Log but don't fail authentication
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(f"Error querying TenantUser: {e}")
        
        request.tenant_id = tenant_id

        user = SupabaseUser(claims=payload, tenant_id=tenant_id)
        return (user, payload)

    def authenticate_header(self, request):
        # Makes DRF answer unauthenticated requests with 401 + WWW-Authenticate
        # instead of 403.
        return self.keyword

    def _split_header(self, header: str) -> tuple[str, Optional[str]]:
        if not header:
            return '', None
        parts = header.split()
        if len(parts) != 2:
            raise exceptions.AuthenticationFailed('Invalid authorization header')
        if parts[0] != self.keyword:
            raise exceptions.AuthenticationFailed('Invalid token header')
        return parts[0], parts[1]

    def _decode_jwt(self, token: str) -> dict:
        config = settings.SUPABASE_CONFIG
        jwt_secret = config.get('jwt_secret')
        try:
            header = jwt.get_unverified_header(token)
        except JWTError as exc:
            raise exceptions.AuthenticationFailed('Invalid token') from exc
        try:
            if jwt_secret:
                return jwt.decode(
                    token,
                    jwt_secret,
                    algorithms=['HS256'],
                    audience=config['jwt_audience'],
                    issuer=config['jwt_issuer'],
                )
            return jwt.decode(
                token,
                self._get_signing_key(token),
                algorithms=['RS256'],
                audience=config['jwt_audience'],
                issuer=config['jwt_issuer'],
            )
        except JWTError as exc:
            if header.get('alg') == 'HS256' and not jwt_secret:
                raise exceptions.AuthenticationFailed('Supabase JWT secret is not configured') from exc
            raise exceptions.AuthenticationFailed('Invalid token') from exc

    def _get_signing_key(self, token: str):
        config = settings.SUPABASE_CONFIG
        if config.get('jwt_secret'):
            return config['jwt_secret']
        jwks = self._get_jwks()
        header = jwt.get_unverified_header(token)
        key_id = header.get('kid')
        for key in jwks.get('keys', []):
            if key['kid'] == key_id:
                return key
        raise exceptions.AuthenticationFailed('Signing key not found')

    def _get_jwks(self) -> dict:
        cache_key = 'supabase_jwks'
        jwks = cache.get(cache_key)
        if jwks:
            return jwks

        jwks_url = f"{settings.SUPABASE_CONFIG['jwt_issuer']}/.well-known/jwks.json"
        headers = {
            'apikey': settings.SUPABASE_CONFIG['anon_key'],
        }
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.get(jwks_url, headers=headers)
                response.raise_for_status()
                jwks = response.json()
        except httpx.HTTPError as exc:
            raise exceptions.AuthenticationFailed('Unable to fetch Supabase signing keys') from exc

        cache.set(cache_key, jwks, timeout=settings.SUPABASE_CONFIG['jwks_cache_timeout'])
        return jwks