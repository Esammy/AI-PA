"""Minimal Policy Enforcer used by unit tests.

Provides a small, dependency-free implementation that reads any
`CapabilityPolicy` for the tenant and role and otherwise falls back to
sensible defaults for the built-in roles.
"""
from __future__ import annotations

import logging
from typing import Dict, List, Tuple

from tenancy.models import CapabilityPolicy
from tenancy.models import ROLE_BOSS_ASSISTANT, ROLE_PUBLIC_ASSISTANT

logger = logging.getLogger(__name__)

# Default allowed scopes for public assistant (restricted)
PUBLIC_DEFAULT_ALLOWED = [
    "calendar.freeBusy.read",
    "calendar.events.insert:public_bookings",
    "email.send:confirmation_only",
]


class PolicyEnforcer:
    """Enforces capability policies for a tenant and agent role.

    This implementation is intentionally simple and tailored to the
    expectations in the unit tests (defaults + optional per-tenant overrides).
    """

    def __init__(self, tenant, agent_role: str):
        self.tenant = tenant
        self.agent_role = agent_role
        self._policy = self._load_policy()
        self._events: List[Dict] = []

    def _load_policy(self) -> Dict:
        """Load capability policy from DB if present, otherwise return defaults."""
        try:
            cp = CapabilityPolicy.objects.for_tenant(self.tenant).filter(agent_role=self.agent_role).first()
            if cp:
                return {
                    'agent_role': self.agent_role,
                    'allowed_tools': cp.allowed_tools or [],
                    'redaction_rules': cp.redaction_rules or {},
                    'context_max_tokens': cp.context_max_tokens,
                }
        except Exception as e:
            logger.debug(f"Error loading CapabilityPolicy: {e}")

        # Defaults
        if self.agent_role == ROLE_PUBLIC_ASSISTANT:
            return {
                'agent_role': self.agent_role,
                'allowed_tools': PUBLIC_DEFAULT_ALLOWED.copy(),
                'redaction_rules': {},
                'context_max_tokens': 2048,
            }

        # Boss assistant: allow everything by default
        return {
            'agent_role': self.agent_role,
            'allowed_tools': ['*'],  # wildcard: allow all
            'redaction_rules': {},
            'context_max_tokens': 4096,
        }

    def is_scope_allowed(self, scope: str) -> bool:
        """Return True if the given scope is allowed under current policy."""
        allowed_tools = self._policy.get('allowed_tools', [])

        # Wildcard grants full access
        if any(tool == '*' for tool in allowed_tools):
            return True

        # Exact match or prefix match (allow scope:subscope or scope:any)
        for tool in allowed_tools:
            if tool == scope:
                return True
            # support ':any' suffix wildcard
            if tool.endswith(':any'):
                prefix = tool[:-4]
                if scope.startswith(prefix):
                    return True
        return False

    def check_scope(self, agent_name: str, scope: str) -> Tuple[bool, str | None]:
        """Check a scope and return (allowed, error_message).

        Also records the check event for auditing.
        """
        allowed = self.is_scope_allowed(scope)
        error = None
        if not allowed:
            error = f"Permission denied for agent '{agent_name}' trying to access scope '{scope}'"
        # Record event
        self._events.append({'agent': agent_name, 'scope': scope, 'allowed': allowed})
        return allowed, error

    def enforce_scope(self, agent_name: str, scope: str) -> None:
        """Raise PermissionError if scope is denied."""
        allowed, error = self.check_scope(agent_name, scope)
        if not allowed:
            raise PermissionError(error)

    def get_policy_events(self) -> List[Dict]:
        """Return recorded policy check events."""
        return list(self._events)

    def get_policy_data(self) -> Dict:
        """Return the effective policy data for the current role."""
        return dict(self._policy)
