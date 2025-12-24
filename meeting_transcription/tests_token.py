from django.test import TestCase, override_settings
import time

from meeting_transcription.auth import generate_ws_token, verify_ws_token
from rest_framework.exceptions import PermissionDenied


@override_settings(WS_TOKEN_SECRET='tests-secret', WS_TOKEN_LIFETIME_SECONDS=10)
class TokenVerificationTests(TestCase):
    def test_verify_valid_token(self):
        payload = {'uid': 'user-1', 'tenant': 'tenant-abc', 'exp': int(time.time()) + 5, 'nonce': 'n1'}
        token = generate_ws_token(payload)
        decoded = verify_ws_token(token)
        self.assertEqual(decoded['uid'], 'user-1')
        self.assertEqual(decoded['tenant'], 'tenant-abc')

    def test_invalid_signature(self):
        payload = {'uid': 'user-1', 'tenant': 'tenant-abc', 'exp': int(time.time()) + 5, 'nonce': 'n1'}
        token = generate_ws_token(payload)
        # Tamper signature
        bad_token = token.split('.')[0] + '.00' * 32
        with self.assertRaises(ValueError) as cm:
            verify_ws_token(bad_token)
        self.assertIn('Invalid token signature', str(cm.exception))

    def test_expired_token(self):
        payload = {'uid': 'user-1', 'tenant': 'tenant-abc', 'exp': int(time.time()) - 60, 'nonce': 'n1'}
        token = generate_ws_token(payload)
        with self.assertRaises(ValueError) as cm:
            verify_ws_token(token)
        self.assertIn('Token expired', str(cm.exception))

    def test_tenant_mismatch(self):
        payload = {'uid': 'u', 'tenant': 't1', 'exp': int(time.time()) + 30, 'nonce': 'n1'}
        token = generate_ws_token(payload)
        with self.assertRaises(PermissionDenied):
            verify_ws_token(token, require_tenant='other-tenant')
