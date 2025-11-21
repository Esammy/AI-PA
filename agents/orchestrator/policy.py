"""
Policy enforcement for orchestrator.

Handles capability policies and permission checking for different agent roles.
"""
import logging
from typing import Dict, List

from django.apps import apps

logger = logging.getLogger(__name__)

# Agent roles
ROLE_BOSS_ASSISTANT = "boss_assistant"
ROLE_PUBLIC_ASSISTANT = "public_assistant"

# Minimum allowed scopes for public assistant
MIN_PUBLIC_ALLOWED_SCOPES = {
    "calendar.freeBusy.read",
    "calendar.events.insert:public_bookings",
    "email.send:confirmation_only",
}


class PolicyEnforcer:
    """
    Enforces capability policies for agent operations.
    
    Checks permissions before tool calls and records policy events.
    """
    
    def __init__(self, tenant, agent_role: str):
        """
        Initialize policy enforcer.
        
        Args:
            tenant: Tenant instance
            agent_role: Role (boss_assistant or public_assistant)
        """
        self.tenant = tenant
        self.agent_role = agent_role
        self.policy_data = self._load_policy()
        self.policy_events = []
    
    def _load_policy(self) -> Dict:
        """Load capability policy for tenant and role."""
        try:
            CapabilityPolicy = apps.get_model('tenancy', 'CapabilityPolicy')
            policy_obj = CapabilityPolicy.objects.for_tenant(self.tenant).filter(
                agent_role=self.agent_role
            ).first()
            
            if policy_obj:
                allowed_tools = policy_obj.allowed_tools or []
                if not allowed_tools:
                    allowed_tools = self._default_allowed_tools()
                
                return {
                    "agent_role": policy_obj.agent_role,
                    "allowed_tools": allowed_tools,
                    "redaction_rules": policy_obj.redaction_rules or {},
                    "context_max_tokens": policy_obj.context_max_tokens,
                    "llm_temperature_override": policy_obj.llm_temperature_override,
                }
            else:
                # Return default policy
                return {
                    "agent_role": self.agent_role,
                    "allowed_tools": self._default_allowed_tools(),
                    "redaction_rules": {"strip_internal_emails": True} if self.agent_role != ROLE_BOSS_ASSISTANT else {},
                    "context_max_tokens": 1536 if self.agent_role != ROLE_BOSS_ASSISTANT else 4096,
                    "llm_temperature_override": None,
                }
        except Exception as e:
            logger.warning(f"Could not load CapabilityPolicy for role {self.agent_role}: {e}")
            return {
                "agent_role": self.agent_role,
                "allowed_tools": self._default_allowed_tools(),
                "redaction_rules": {"strip_internal_emails": True} if self.agent_role != ROLE_BOSS_ASSISTANT else {},
                "context_max_tokens": 1536 if self.agent_role != ROLE_BOSS_ASSISTANT else 4096,
                "llm_temperature_override": None,
            }
    
    def _default_allowed_tools(self) -> List[str]:
        """Get default allowed tools for role."""
        if self.agent_role == ROLE_BOSS_ASSISTANT:
            return [
                "calendar.freeBusy.read",
                "calendar.events.read",
                "calendar.events.insert:primary",
                "email.send:any",
                "reporting.notify:any",
            ]
        return [
            "calendar.freeBusy.read",
            "calendar.events.insert:public_bookings",
            "email.send:confirmation_only",
        ]
    
    def is_scope_allowed(self, scope: str) -> bool:
        """
        Check if a scope is allowed for the current role.
        
        Args:
            scope: Scope to check (e.g., "calendar.freeBusy.read")
        
        Returns:
            True if allowed, False otherwise
        """
        allowed = set(self.policy_data.get("allowed_tools", []))
        
        # Public assistant always has minimum scopes
        if self.agent_role != ROLE_BOSS_ASSISTANT:
            allowed = allowed.union(MIN_PUBLIC_ALLOWED_SCOPES)
        
        is_allowed = scope in allowed
        
        # Log the check
        try:
            logger.info(
                "Policy check",
                extra={
                    "tenant_id": str(self.tenant.id),
                    "agent_role": self.agent_role,
                    "scope": scope,
                    "allowed": list(allowed),
                    "result": is_allowed,
                },
            )
        except Exception:
            pass
        
        return is_allowed
    
    def check_scope(self, agent_name: str, scope: str) -> tuple[bool, str | None]:
        """
        Check if scope is allowed and return result with error message.
        
        Args:
            agent_name: Name of agent requesting permission
            scope: Scope to check
        
        Returns:
            Tuple of (is_allowed, error_message)
        """
        if self.is_scope_allowed(scope):
            return True, None
        
        error_msg = f"Permission denied: {scope} not allowed for {self.agent_role}"
        self.record_policy_event(agent_name, scope, error_msg)
        return False, error_msg
    
    def enforce_scope(self, agent_name: str, scope: str) -> None:
        """
        Enforce scope permission, raising exception if denied.
        
        Args:
            agent_name: Name of agent requesting permission
            scope: Scope to check
        
        Raises:
            PermissionError: If scope is not allowed
        """
        allowed, error_msg = self.check_scope(agent_name, scope)
        if not allowed:
            raise PermissionError(error_msg)
    
    def record_policy_event(self, agent_name: str, scope: str, reason: str) -> None:
        """
        Record a policy event (denial or other).
        
        Args:
            agent_name: Name of agent
            scope: Scope that was checked
            reason: Reason for the event
        """
        try:
            event = {
                "agent": agent_name,
                "scope": scope,
                "reason": reason,
            }
            self.policy_events.append(event)
            logger.warning(f"Policy event: {event}")
        except Exception as e:
            logger.warning(f"Failed to record policy event: {e}", exc_info=True)
    
    def get_policy_events(self) -> List[Dict]:
        """Get all recorded policy events."""
        return self.policy_events.copy()
    
    def get_policy_data(self) -> Dict:
        """Get the loaded policy data."""
        return self.policy_data.copy()

