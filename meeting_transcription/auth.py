"""Utilities for creating and verifying short-lived HMAC-signed WS tokens.

Tokens are produced by `WSTokenView` and have the format:

    <base64url(payload)>.{hex_hmac_signature}

where payload is a compact JSON containing at least: uid, tenant, exp, nonce.

This module provides:
- generate_ws_token(payload, secret=None)
- verify_ws_token(token, require_tenant=None)

The verifier raises ValueError for malformed/expired/invalid signatures and
`rest_framework.exceptions.PermissionDenied` for tenant mismatches.
"""

from __future__ import annotations

import json
import time
import base64
import hmac
import hashlib
from typing import Optional, Dict, Any

from django.conf import settings
from rest_framework.exceptions import PermissionDenied


def _get_secret() -> str:
    return getattr(settings, 'WS_TOKEN_SECRET', None) or settings.SECRET_KEY


def _b64url_encode_no_pad(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _b64url_decode_no_pad(data_str: str) -> bytes:
    # Add '=' padding if necessary
    padding = '=' * (-len(data_str) % 4)
    return base64.urlsafe_b64decode(data_str + padding)


def generate_ws_token(payload: Optional[Dict[str, Any]] = None, secret: Optional[str] = None) -> str:
    """Generate an HMAC-signed WS token for testing or server-side uses.

    The payload should be a dict; if not provided we create an empty payload.
    This function does not add authentication checks and should only be used by
    trusted server-side code (e.g., tests or admin tooling).
    """
    secret = secret or _get_secret()
    payload = dict(payload or {})
    if 'exp' not in payload:
        payload['exp'] = int(time.time()) + int(getattr(settings, 'WS_TOKEN_LIFETIME_SECONDS', 120))
    if 'nonce' not in payload:
        import uuid

        payload['nonce'] = str(uuid.uuid4())

    # Compact stable JSON
    payload_json = json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8')
    payload_b64 = _b64url_encode_no_pad(payload_json)

    signature = hmac.new(secret.encode('utf-8'), payload_b64.encode('ascii'), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{signature}"


def verify_ws_token(token: str, require_tenant: Optional[str] = None, consume: bool = False) -> Dict[str, Any]:
    """Verify the token signature and expiry.

    Args:
        token: token string produced by `generate_ws_token` or `WSTokenView`
        require_tenant: if provided, the returned payload must include a matching tenant id.
        consume: if True, mark the token's nonce as used so the token cannot be
            replayed (tokens travel in the WebSocket URL and can leak via logs).

    Returns:
        Decoded payload as a dict when verification succeeds.

    Raises:
        ValueError: for invalid/malformed tokens, bad signature, or expired tokens.
        PermissionDenied: if `require_tenant` is provided and does not match payload['tenant'].
    """
    if not token or '.' not in token:
        raise ValueError('Malformed token')

    try:
        payload_b64, signature = token.rsplit('.', 1)
    except Exception:
        raise ValueError('Malformed token')

    secret = _get_secret()
    expected_sig = hmac.new(secret.encode('utf-8'), payload_b64.encode('ascii'), hashlib.sha256).hexdigest()

    # Use constant-time comparison
    if not hmac.compare_digest(expected_sig, signature):
        raise ValueError('Invalid token signature')

    try:
        payload_json = _b64url_decode_no_pad(payload_b64)
        payload = json.loads(payload_json)
    except Exception:
        raise ValueError('Invalid token payload')

    now = int(time.time())
    exp = int(payload.get('exp', 0) or 0)
    if exp <= now:
        raise ValueError('Token expired')

    if require_tenant is not None:
        if str(payload.get('tenant')) != str(require_tenant):
            raise PermissionDenied('Tenant mismatch')

    if consume:
        from django.core.cache import cache
        nonce = payload.get('nonce')
        if not nonce:
            raise ValueError('Token missing nonce')
        # cache.add is atomic: it only succeeds the first time this nonce is seen.
        if not cache.add(f"ws_token_nonce:{nonce}", 1, timeout=max(exp - now, 1)):
            raise ValueError('Token already used')

    return payload
