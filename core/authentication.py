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
        
        # Extract tenant_id from user_metadata (stored during signup)
        # Supabase includes user_metadata in the JWT claims
        user_metadata = payload.get('user_metadata', {})
        tenant_id = user_metadata.get('tenant_id') or payload.get(settings.SUPABASE_CONFIG['tenant_claim'])
        
        request.tenant_id = tenant_id

        user = SupabaseUser(claims=payload, tenant_id=tenant_id)
        return (user, payload)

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
        header = jwt.get_unverified_header(token)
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