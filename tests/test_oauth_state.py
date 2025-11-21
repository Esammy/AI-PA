"""
Unit tests for OAuth state management.
"""
import base64
import json

from django.core.cache import cache
from django.test import TestCase, override_settings

from services.oauth_state import OAuthStateManager


class OAuthStateManagerTestCase(TestCase):
    """Test cases for OAuthStateManager."""
    
    def setUp(self):
        """Clear cache before each test."""
        cache.clear()
    
    def tearDown(self):
        """Clear cache after each test."""
        cache.clear()
    
    def test_create_state_success(self):
        """Test successful state creation."""
        state = OAuthStateManager.create_state(
            tenant_id="test-tenant",
            redirect_url="",
            service_type="google_calendar",
        )
        
        self.assertIsNotNone(state)
        self.assertIsInstance(state, str)
        
        # Should be base64 encoded
        try:
            decoded = base64.urlsafe_b64decode(state)
            self.assertIsNotNone(decoded)
        except Exception:
            self.fail("State is not valid base64")
    
    def test_create_state_with_redirect_url(self):
        """Test state creation with redirect URL."""
        with override_settings(OAUTH_REDIRECT_URL_WHITELIST=["https://example.com"]):
            state = OAuthStateManager.create_state(
                tenant_id="test-tenant",
                redirect_url="https://example.com/callback",
                service_type="google_calendar",
            )
            
            self.assertIsNotNone(state)
    
    def test_create_state_invalid_redirect_url(self):
        """Test that invalid redirect URL is rejected."""
        with override_settings(OAUTH_REDIRECT_URL_WHITELIST=["https://example.com"]):
            with self.assertRaises(ValueError) as context:
                OAuthStateManager.create_state(
                    tenant_id="test-tenant",
                    redirect_url="https://evil.com/callback",
                    service_type="google_calendar",
                )
            
            self.assertIn("not whitelisted", str(context.exception))
    
    def test_create_state_empty_redirect_url_allowed(self):
        """Test that empty redirect URL is allowed."""
        # Should not raise
        state = OAuthStateManager.create_state(
            tenant_id="test-tenant",
            redirect_url="",
            service_type="google_calendar",
        )
        
        self.assertIsNotNone(state)
    
    def test_verify_state_success(self):
        """Test successful state verification."""
        # Create state
        state = OAuthStateManager.create_state(
            tenant_id="test-tenant",
            redirect_url="",
            service_type="google_calendar",
            user_id="user-123",
        )
        
        # Verify state
        payload = OAuthStateManager.verify_state(state)
        
        self.assertIsNotNone(payload)
        self.assertEqual(payload["tenant_id"], "test-tenant")
        self.assertEqual(payload["service_type"], "google_calendar")
        self.assertEqual(payload["user_id"], "user-123")
    
    def test_verify_state_one_time_use(self):
        """Test that state can only be used once."""
        # Create state
        state = OAuthStateManager.create_state(
            tenant_id="test-tenant",
            redirect_url="",
            service_type="google_calendar",
        )
        
        # First verification should succeed
        payload = OAuthStateManager.verify_state(state)
        self.assertIsNotNone(payload)
        
        # Second verification should fail (state deleted)
        with self.assertRaises(ValueError) as context:
            OAuthStateManager.verify_state(state)
        
        self.assertIn("expired or not found", str(context.exception).lower())
    
    def test_verify_state_invalid_format(self):
        """Test that invalid state format is rejected."""
        invalid_state = "invalid_base64_string"
        
        with self.assertRaises(ValueError):
            OAuthStateManager.verify_state(invalid_state)
    
    def test_verify_state_tampered_signature(self):
        """Test that tampered signature is detected."""
        # Create valid state
        state = OAuthStateManager.create_state(
            tenant_id="test-tenant",
            redirect_url="",
            service_type="google_calendar",
        )
        
        # Decode and tamper with signature
        decoded = base64.urlsafe_b64decode(state)
        state_data = json.loads(decoded)
        state_data["sig"] = "tampered_signature"
        
        # Re-encode
        tampered_state = base64.urlsafe_b64encode(
            json.dumps(state_data).encode()
        ).decode()
        
        # Verification should fail
        with self.assertRaises(ValueError) as context:
            OAuthStateManager.verify_state(tampered_state)
        
        self.assertIn("signature invalid", str(context.exception).lower())
    
    def test_verify_state_missing_fields(self):
        """Test that state with missing fields is rejected."""
        # Create state with missing signature
        state_data = {"id": "test-id"}
        invalid_state = base64.urlsafe_b64encode(
            json.dumps(state_data).encode()
        ).decode()
        
        with self.assertRaises(ValueError):
            OAuthStateManager.verify_state(invalid_state)
    
    def test_verify_state_empty_string(self):
        """Test that empty state string is rejected."""
        with self.assertRaises(ValueError) as context:
            OAuthStateManager.verify_state("")
        
        self.assertIn("required", str(context.exception).lower())
    
    @override_settings(OAUTH_STATE_MAX_AGE_SECONDS=1)
    def test_state_expiration(self):
        """Test that state expires after configured time."""
        import time
        
        # Create state with 1 second expiration
        state = OAuthStateManager.create_state(
            tenant_id="test-tenant",
            redirect_url="",
            service_type="google_calendar",
        )
        
        # Wait for expiration
        time.sleep(2)
        
        # Verification should fail
        with self.assertRaises(ValueError) as context:
            OAuthStateManager.verify_state(state)
        
        self.assertIn("expired", str(context.exception).lower())
    
    def test_state_contains_all_required_fields(self):
        """Test that verified state contains all required fields."""
        state = OAuthStateManager.create_state(
            tenant_id="test-tenant-123",
            redirect_url="https://example.com/callback",
            service_type="google_calendar",
            user_id="user-456",
        )
        
        payload = OAuthStateManager.verify_state(state)
        
        # Check all required fields
        self.assertIn("state_id", payload)
        self.assertIn("tenant_id", payload)
        self.assertIn("redirect_url", payload)
        self.assertIn("service_type", payload)
        self.assertIn("user_id", payload)
        self.assertIn("created_at", payload)
        
        # Verify values
        self.assertEqual(payload["tenant_id"], "test-tenant-123")
        self.assertEqual(payload["redirect_url"], "https://example.com/callback")
        self.assertEqual(payload["service_type"], "google_calendar")
        self.assertEqual(payload["user_id"], "user-456")
    
    @override_settings(OAUTH_REDIRECT_URL_WHITELIST=[])
    def test_empty_whitelist_allows_all(self):
        """Test that empty whitelist allows all URLs (dev mode)."""
        # Should not raise even with non-whitelisted URL
        state = OAuthStateManager.create_state(
            tenant_id="test-tenant",
            redirect_url="https://any-domain.com/callback",
            service_type="google_calendar",
        )
        
        self.assertIsNotNone(state)

