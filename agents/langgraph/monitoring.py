"""
Monitoring and Observability for LangGraph Boss Chat workflow.

Provides structured logging and metrics for:
- Agent execution times
- Routing decisions
- State transitions
- Error tracking
- Performance metrics
"""
from __future__ import annotations

import logging
import time
from typing import Dict, Any, Optional
from contextlib import contextmanager
from datetime import datetime

from .state import BossChatState

logger = logging.getLogger(__name__)


class LangGraphMetrics:
    """Metrics collector for LangGraph workflow."""
    
    def __init__(self, conversation_id: Optional[str] = None, tenant_id: Optional[str] = None):
        """
        Initialize metrics collector.
        
        Args:
            conversation_id: Conversation ID for tracking
            tenant_id: Tenant ID for tracking
        """
        self.conversation_id = conversation_id
        self.tenant_id = tenant_id
        self.start_time = time.time()
        self.agent_executions: list[Dict[str, Any]] = []
        self.routing_decisions: list[Dict[str, Any]] = []
        self.errors: list[Dict[str, Any]] = []
        self.state_transitions: list[Dict[str, Any]] = []
    
    def log_agent_execution(
        self,
        agent_name: str,
        execution_time_ms: float,
        status: str = "success",
        input_size: Optional[int] = None,
        output_size: Optional[int] = None,
        error: Optional[str] = None,
    ):
        """
        Log agent execution metrics.
        
        Args:
            agent_name: Name of the agent
            execution_time_ms: Execution time in milliseconds
            status: Execution status (success, failed, error)
            input_size: Size of input data (optional)
            output_size: Size of output data (optional)
            error: Error message if failed (optional)
        """
        metric = {
            "agent": agent_name,
            "execution_time_ms": round(execution_time_ms, 2),
            "status": status,
            "timestamp": datetime.utcnow().isoformat(),
        }
        
        if input_size is not None:
            metric["input_size"] = input_size
        if output_size is not None:
            metric["output_size"] = output_size
        if error:
            metric["error"] = error
        
        self.agent_executions.append(metric)
        
        # Log to structured logger
        logger.info(
            f"Agent execution: {agent_name}",
            extra={
                "metric_type": "agent_execution",
                "conversation_id": self.conversation_id,
                "tenant_id": self.tenant_id,
                **metric,
            }
        )
    
    def log_routing_decision(
        self,
        from_agent: str,
        to_agent: str,
        intent: Optional[str] = None,
        reason: Optional[str] = None,
        confidence: Optional[float] = None,
    ):
        """
        Log routing decision.
        
        Args:
            from_agent: Source agent
            to_agent: Target agent
            intent: Detected intent (optional)
            reason: Routing reason (optional)
            confidence: Confidence score (optional)
        """
        metric = {
            "from_agent": from_agent,
            "to_agent": to_agent,
            "timestamp": datetime.utcnow().isoformat(),
        }
        
        if intent:
            metric["intent"] = intent
        if reason:
            metric["reason"] = reason
        if confidence is not None:
            metric["confidence"] = confidence
        
        self.routing_decisions.append(metric)
        
        # Log to structured logger
        logger.info(
            f"Routing decision: {from_agent} -> {to_agent}",
            extra={
                "metric_type": "routing_decision",
                "conversation_id": self.conversation_id,
                "tenant_id": self.tenant_id,
                **metric,
            }
        )
    
    def log_state_transition(
        self,
        from_state: str,
        to_state: str,
        agent: Optional[str] = None,
        state_summary: Optional[Dict[str, Any]] = None,
    ):
        """
        Log state transition.
        
        Args:
            from_state: Previous state name
            to_state: New state name
            agent: Agent that caused transition (optional)
            state_summary: Summary of state changes (optional)
        """
        metric = {
            "from_state": from_state,
            "to_state": to_state,
            "timestamp": datetime.utcnow().isoformat(),
        }
        
        if agent:
            metric["agent"] = agent
        if state_summary:
            metric["state_summary"] = state_summary
        
        self.state_transitions.append(metric)
        
        # Log to structured logger
        logger.debug(
            f"State transition: {from_state} -> {to_state}",
            extra={
                "metric_type": "state_transition",
                "conversation_id": self.conversation_id,
                "tenant_id": self.tenant_id,
                **metric,
            }
        )
    
    def log_error(
        self,
        agent: str,
        error_type: str,
        error_message: str,
        error_context: Optional[Dict[str, Any]] = None,
    ):
        """
        Log error with context.
        
        Args:
            agent: Agent where error occurred
            error_type: Type of error
            error_message: Error message
            error_context: Additional context (optional)
        """
        metric = {
            "agent": agent,
            "error_type": error_type,
            "error_message": error_message,
            "timestamp": datetime.utcnow().isoformat(),
        }
        
        if error_context:
            metric["error_context"] = error_context
        
        self.errors.append(metric)
        
        # Log to structured logger
        logger.error(
            f"Error in {agent}: {error_message}",
            extra={
                "metric_type": "error",
                "conversation_id": self.conversation_id,
                "tenant_id": self.tenant_id,
                **metric,
            },
            exc_info=error_context.get("exception") if error_context else None,
        )
    
    def log_workflow_completion(
        self,
        final_state: BossChatState,
        total_agents_executed: int,
    ):
        """
        Log workflow completion with summary metrics.
        
        Args:
            final_state: Final state after workflow completion
            total_agents_executed: Total number of agents executed
        """
        total_time_ms = (time.time() - self.start_time) * 1000
        
        # Calculate summary metrics
        successful_agents = sum(1 for ex in self.agent_executions if ex["status"] == "success")
        failed_agents = sum(1 for ex in self.agent_executions if ex["status"] == "failed")
        total_errors = len(self.errors)
        
        # Calculate average execution time
        if self.agent_executions:
            avg_execution_time = sum(ex["execution_time_ms"] for ex in self.agent_executions) / len(self.agent_executions)
        else:
            avg_execution_time = 0
        
        summary = {
            "total_execution_time_ms": round(total_time_ms, 2),
            "total_agents_executed": total_agents_executed,
            "successful_agents": successful_agents,
            "failed_agents": failed_agents,
            "total_errors": total_errors,
            "average_agent_execution_time_ms": round(avg_execution_time, 2),
            "routing_decisions_count": len(self.routing_decisions),
            "state_transitions_count": len(self.state_transitions),
            "intent": final_state.get("intent"),
            "final_response_length": len(final_state.get("final_response", "")),
            "timestamp": datetime.utcnow().isoformat(),
        }
        
        # Log to structured logger
        logger.info(
            "LangGraph workflow completed",
            extra={
                "metric_type": "workflow_completion",
                "conversation_id": self.conversation_id,
                "tenant_id": self.tenant_id,
                **summary,
            }
        )
        
        return summary
    
    def get_summary(self) -> Dict[str, Any]:
        """
        Get summary of all metrics.
        
        Returns:
            Dictionary with all collected metrics
        """
        total_time_ms = (time.time() - self.start_time) * 1000
        
        return {
            "conversation_id": self.conversation_id,
            "tenant_id": self.tenant_id,
            "total_execution_time_ms": round(total_time_ms, 2),
            "agent_executions": self.agent_executions,
            "routing_decisions": self.routing_decisions,
            "state_transitions": self.state_transitions,
            "errors": self.errors,
            "summary": {
                "total_agents": len(self.agent_executions),
                "successful_agents": sum(1 for ex in self.agent_executions if ex["status"] == "success"),
                "failed_agents": sum(1 for ex in self.agent_executions if ex["status"] == "failed"),
                "total_errors": len(self.errors),
                "total_routing_decisions": len(self.routing_decisions),
                "total_state_transitions": len(self.state_transitions),
            },
        }


@contextmanager
def track_agent_execution(
    metrics: LangGraphMetrics,
    agent_name: str,
    state: Optional[BossChatState] = None,
):
    """
    Context manager to track agent execution time.
    
    Usage:
        with track_agent_execution(metrics, "orchestrator_agent", state):
            # Agent code here
            pass
    
    Args:
        metrics: Metrics collector instance
        agent_name: Name of the agent
        state: Current state (optional, for input size calculation)
    
    Yields:
        None
    """
    start_time = time.time()
    status = "success"
    error = None
    
    try:
        yield
    except Exception as e:
        status = "failed"
        error = str(e)
        raise
    finally:
        execution_time_ms = (time.time() - start_time) * 1000
        
        # Calculate input/output sizes if state provided
        input_size = None
        output_size = None
        if state:
            input_size = len(str(state.get("user_message", "")))
            agent_outputs = state.get("agent_outputs", {})
            if agent_name.replace("_agent", "") in agent_outputs:
                output_size = len(str(agent_outputs[agent_name.replace("_agent", "")]))
        
        metrics.log_agent_execution(
            agent_name=agent_name,
            execution_time_ms=execution_time_ms,
            status=status,
            input_size=input_size,
            output_size=output_size,
            error=error,
        )


def log_intent_classification(
    metrics: LangGraphMetrics,
    user_message: str,
    intent: str,
    next_agents: list[str],
    confidence: Optional[float] = None,
    reasoning: Optional[str] = None,
    used_fallback: bool = False,
):
    """
    Log intent classification result.
    
    Args:
        metrics: Metrics collector instance
        user_message: User's message
        intent: Classified intent
        next_agents: List of next agents to execute
        confidence: Confidence score (optional)
        reasoning: Reasoning for classification (optional)
        used_fallback: Whether fallback classification was used (optional)
    """
    logger.info(
        f"Intent classified: {intent}",
        extra={
            "metric_type": "intent_classification",
            "conversation_id": metrics.conversation_id,
            "tenant_id": metrics.tenant_id,
            "intent": intent,
            "next_agents": next_agents,
            "confidence": confidence,
            "reasoning": reasoning,
            "used_fallback": used_fallback,
            "user_message_length": len(user_message),
            "timestamp": datetime.utcnow().isoformat(),
        }
    )


def log_tool_execution(
    metrics: LangGraphMetrics,
    agent_name: str,
    tool_name: str,
    operation: str,
    success: bool,
    execution_time_ms: Optional[float] = None,
    error: Optional[str] = None,
):
    """
    Log tool execution.
    
    Args:
        metrics: Metrics collector instance
        agent_name: Agent that used the tool
        tool_name: Name of the tool
        operation: Operation performed
        success: Whether operation succeeded
        execution_time_ms: Execution time in milliseconds (optional)
        error: Error message if failed (optional)
    """
    logger.info(
        f"Tool execution: {tool_name}.{operation}",
        extra={
            "metric_type": "tool_execution",
            "conversation_id": metrics.conversation_id,
            "tenant_id": metrics.tenant_id,
            "agent": agent_name,
            "tool": tool_name,
            "operation": operation,
            "success": success,
            "execution_time_ms": execution_time_ms,
            "error": error,
            "timestamp": datetime.utcnow().isoformat(),
        }
    )

