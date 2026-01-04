Meeting Transcription WS Token verification
===========================================

Overview
--------

The frontend obtains a short-lived HMAC-signed token from the endpoint:

  GET /api/v1/minutes/ws-token/

It sends this token to the WebSocket server as a query parameter: `?ws_token=<token>`.

Server-side verification
------------------------

Use `meeting_transcription.auth.verify_ws_token(token, require_tenant=None)` to verify the
HMAC signature and expiry. The function returns the token payload as a dict on success.

Example usage in a Channels consumer (connect handler):

```python
from urllib.parse import parse_qs
from meeting_transcription.auth import verify_ws_token

async def websocket_connect(self, message):
    qs = parse_qs(self.scope.get('query_string', b'').decode('ascii'))
    token = (qs.get('ws_token') or [None])[0]
    if not token:
        await self.close(code=4001)
        return

    try:
        payload = verify_ws_token(token, require_tenant=self.scope.get('tenant_id'))
    except Exception as exc:
        # Close connection with application-specific close code
        await self.close(code=4002)
        return

    # Attach payload to scope for later reference
    self.scope['ws_token_payload'] = payload
    await self.accept()
```

Notes
-----
- Tokens have a short TTL (default `WS_TOKEN_LIFETIME_SECONDS`, default 120s) and are HMAC-signed
  using `WS_TOKEN_SECRET` (falls back to `SECRET_KEY`).
- The token payload includes `tenant` which should be checked against the connecting scope to
  enforce tenant isolation.
- The token format and verification helpers are intentionally simple and stateless for scalability.
