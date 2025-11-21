"""
Unit tests for orchestrator policy enforcement.
"""
import pytest
from django.test import TestCase

from agents.orchestrator.policy import (
    PolicyEnforcer,
    ROLE_BOSS_ASSISTANT,
    ROLE_PUBLIC_ASSISTANT,
)
from tenancy.models import Tenant, CapabilityPolicy


class PolicyEnforcerTestCase(TestCase):
    """Test cases for PolicyEnforcer class."""
    
    def setUp(self):
        """Set up test tenant."""
        self.tenant = Tenant.objects.create(
            external_id="test-tenant-policy",
            name="Policy Test Tenant",
            slug="policy-test",
        )
    
    def test_boss_assistant_has_full_access(self):
        """Test that boss assistant has access to all scopes."""
        enforcer = PolicyEnforcer(self.tenant, ROLE_BOSS_ASSISTANT)
        
        # Boss should have primary calendar access
        self.assertTrue(enforcer.is_scope_allowed("calendar.events.insert:primary"))
        
        # Boss should have any email access
        self.assertTrue(enforcer.is_scope_allowed("email.send:any"))
        
        # Boss should have any reporting access
        self.assertTrue(enforcer.is_scope_allowed("reporting.notify:any"))
    
    def test_public_assistant_has_restricted_access(self):
        """Test that public assistant has restricted access."""
        enforcer = PolicyEnforcer(self.tenant, ROLE_PUBLIC_ASSISTANT)
        
        # Public should have freeBusy read access
        self.assertTrue(enforcer.is_scope_allowed("calendar.freeBusy.read"))
        
        # Public should have public booking access
        self.assertTrue(enforcer.is_scope_allowed("calendar.events.insert:public_bookings"))
        
        # Public should have confirmation email access
        self.assertTrue(enforcer.is_scope_allowed("email.send:confirmation_only"))
        
        # Public should NOT have primary calendar access
        self.assertFalse(enforcer.is_scope_allowed("calendar.events.insert:primary"))
        
        # Public should NOT have any email access
        self.assertFalse(enforcer.is_scope_allowed("email.send:any"))
    
    def test_check_scope_returns_error_message(self):
        """Test that check_scope returns appropriate error messages."""
        enforcer = PolicyEnforcer(self.tenant, ROLE_PUBLIC_ASSISTANT)
        
        # Allowed scope
        allowed, error = enforcer.check_scope("test_agent", "calendar.freeBusy.read")
        self.assertTrue(allowed)
        self.assertIsNone(error)
        
        # Denied scope
        allowed, error = enforcer.check_scope("test_agent", "calendar.events.insert:primary")
        self.assertFalse(allowed)
        self.assertIsNotNone(error)
        self.assertIn("Permission denied", error)
    
    def test_enforce_scope_raises_exception(self):
        """Test that enforce_scope raises PermissionError when denied."""
        enforcer = PolicyEnforcer(self.tenant, ROLE_PUBLIC_ASSISTANT)
        
        # Should not raise for allowed scope
        try:
            enforcer.enforce_scope("test_agent", "calendar.freeBusy.read")
        except PermissionError:
            self.fail("enforce_scope raised PermissionError for allowed scope")
        
        # Should raise for denied scope
        with self.assertRaises(PermissionError):
            enforcer.enforce_scope("test_agent", "calendar.events.insert:primary")
    
    def test_policy_event_recording(self):
        """Test that policy events are recorded correctly."""
        enforcer = PolicyEnforcer(self.tenant, ROLE_PUBLIC_ASSISTANT)
        
        # Check a denied scope
        enforcer.check_scope("test_agent", "calendar.events.insert:primary")
        
        # Verify event was recorded
        events = enforcer.get_policy_events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["agent"], "test_agent")
        self.assertEqual(events[0]["scope"], "calendar.events.insert:primary")
    
    def test_custom_policy_configuration(self):
        """Test that custom capability policies are loaded correctly."""
        # Create custom policy for boss assistant
        custom_policy = CapabilityPolicy.objects.create(
            tenant=self.tenant,
            agent_role=ROLE_BOSS_ASSISTANT,
            allowed_tools=["calendar.freeBusy.read"],  # Restricted boss
            redaction_rules={"test": True},
            context_max_tokens=2048,
        )
        
        enforcer = PolicyEnforcer(self.tenant, ROLE_BOSS_ASSISTANT)
        
        # Boss should only have the configured scope
        self.assertTrue(enforcer.is_scope_allowed("calendar.freeBusy.read"))
        
        # Boss should NOT have other scopes (custom policy overrides defaults)
        # Note: This depends on implementation - adjust if defaults are always included
        policy_data = enforcer.get_policy_data()
        self.assertEqual(policy_data["context_max_tokens"], 2048)
        self.assertEqual(policy_data["redaction_rules"], {"test": True})
    
    def test_policy_data_retrieval(self):
        """Test that policy data can be retrieved."""
        enforcer = PolicyEnforcer(self.tenant, ROLE_PUBLIC_ASSISTANT)
        
        policy_data = enforcer.get_policy_data()
        
        self.assertIsInstance(policy_data, dict)
        self.assertEqual(policy_data["agent_role"], ROLE_PUBLIC_ASSISTANT)
        self.assertIn("allowed_tools", policy_data)
        self.assertIn("redaction_rules", policy_data)
        self.assertIn("context_max_tokens", policy_data)

