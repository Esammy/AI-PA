"""
Base class for all agents.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict

from django.apps import apps


class BaseAgent(ABC):
    """
    Abstract base class for all agents.
    
    All agents must implement the execute method.
    """

    def __init__(self, tenant, **kwargs):
        """
        Initialize agent.
        
        Args:
            tenant: Tenant instance
            **kwargs: Agent-specific configuration
        """
        self.tenant = tenant
        self.config = kwargs

    @abstractmethod
    def execute(self, input_data: Dict[str, Any], context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Execute the agent's primary function.
        
        Args:
            input_data: Input data for the agent
            context: Optional context from orchestrator or other agents
        
        Returns:
            Result dictionary with success status and output data
        """
        pass

    def get_agent_name(self) -> str:
        """Get the agent's name."""
        return self.__class__.__name__.replace('Agent', '').lower()

    def log_execution(self, status: str, input_data: Dict, output_data: Dict, error: str | None = None):
        """Log agent execution to database."""
        try:
            AgentExecution = apps.get_model('tenancy', 'AgentExecution')
            
            AgentExecution.objects.create(
                tenant=self.tenant,
                name=f"{self.get_agent_name()}: {self._get_execution_name(input_data)}",
                agent_type=self.get_agent_name(),
                status=status,
                input_payload=input_data,
                output_payload=output_data,
                error=error or "",  # Use empty string instead of None
            )
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Failed to log agent execution: {e}", exc_info=True)

    def _get_execution_name(self, input_data: Dict) -> str:
        """Generate a human-readable name for the execution."""
        # Override in subclasses for better naming
        return "execution"

