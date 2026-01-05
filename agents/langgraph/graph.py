"""
LangGraph workflow definition for Boss Chat Agent.

Defines the graph structure, nodes, and conditional routing logic.
"""
from __future__ import annotations

import logging
from typing import Literal

from langgraph.graph import StateGraph, END

from .state import BossChatState, validate_state
from .monitoring import LangGraphMetrics, track_agent_execution, log_intent_classification
from .orchestrator_agent import OrchestratorAgent
from .calendar_meeting_agent import CalendarMeetingAgent
from .meeting_minutes_agent import MeetingMinutesAgent
from .message_agent import MessageAgent
from .general_agent import GeneralAgent
from .responder_agent import ResponderAgent

logger = logging.getLogger(__name__)


class BossChatGraph:
    """
    LangGraph workflow for Boss Chat Agent.
    
    Workflow:
    START → orchestrator → [specialized agents] → responder → END
    """
    
    def __init__(self, tenant):
        """
        Initialize the graph with tenant context.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
        
        # Initialize agents
        self.orchestrator = OrchestratorAgent(tenant)
        self.calendar_meeting = CalendarMeetingAgent(tenant)
        self.meeting_minutes = MeetingMinutesAgent(tenant)
        self.message = MessageAgent(tenant)
        self.general = GeneralAgent(tenant)
        self.responder = ResponderAgent(tenant)
        
        # Build graph
        self.graph = self._build_graph()
    
    def _build_graph(self) -> StateGraph:
        """
        Build the LangGraph workflow.
        
        Returns:
            Compiled StateGraph
        """
        workflow = StateGraph(BossChatState)
        
        # Add nodes
        workflow.add_node("orchestrator", self.orchestrator.run)
        workflow.add_node("calendar_meeting", self.calendar_meeting.run)
        workflow.add_node("meeting_minutes", self.meeting_minutes.run)
        workflow.add_node("message", self.message.run)
        workflow.add_node("general", self.general.run)
        workflow.add_node("responder", self.responder.run)
        
        # Set entry point
        workflow.set_entry_point("orchestrator")
        
        # Add conditional edge from orchestrator
        workflow.add_conditional_edges(
            "orchestrator",
            self._route_from_orchestrator,
            {
                "calendar_meeting": "calendar_meeting",
                "meeting_minutes": "meeting_minutes",
                "message": "message",
                "general": "general",
                "responder": "responder",  # Direct response for simple cases
            }
        )
        
        # Add conditional edge from calendar_meeting (check if invitation needed)
        workflow.add_conditional_edges(
            "calendar_meeting",
            self._should_send_invitation_or_notification,
            {
                "message": "message",  # Send invitation/notification
                "responder": "responder",  # Skip message agent
            }
        )
        
        # All other agents lead to responder
        workflow.add_edge("meeting_minutes", "responder")
        workflow.add_edge("general", "responder")
        workflow.add_edge("message", "responder")
        workflow.add_edge("responder", END)
        
        return workflow.compile()
    
    def _route_from_orchestrator(self, state: BossChatState) -> Literal[
        "calendar_meeting",
        "meeting_minutes",
        "message",
        "general",
        "responder"
    ]:
        """
        Route from orchestrator to appropriate agent.
        
        Args:
            state: Current state
        
        Returns:
            Next node name
        """
        next_agents = state.get("next_agents", [])
        intent = state.get("intent", "")
        
        # Get metrics from state if available
        metrics = state.get("metadata", {}).get("metrics")
        
        if not next_agents:
            # No agents specified, go to responder
            logger.warning("No agents specified by orchestrator, routing to responder")
            if metrics:
                metrics.log_routing_decision("orchestrator", "responder", intent, "No agents specified")
            return "responder"
        
        # Route to first agent in the list (sequential execution)
        first_agent = next_agents[0]
        
        # Map agent names to node names
        agent_to_node = {
            "calendar_meeting_agent": "calendar_meeting",
            "meeting_minutes_agent": "meeting_minutes",
            "message_agent": "message",
            "general_agent": "general",
        }
        
        node_name = agent_to_node.get(first_agent, "responder")
        
        if node_name == "responder":
            logger.warning(f"Unknown agent '{first_agent}', routing to responder")
        
        logger.info(f"Routing from orchestrator to: {node_name} (intent: {intent})")
        
        # Log routing decision
        if metrics:
            metrics.log_routing_decision("orchestrator", node_name, intent, f"Routing to {first_agent}")
        
        return node_name
    
    def _should_send_invitation_or_notification(self, state: BossChatState) -> Literal["message", "responder"]:
        """
        Check if message_agent should execute after calendar_meeting_agent.
        
        Checks for:
        - Post-booking invitation (if booking succeeded) - ALWAYS send if booking succeeds
        - Update notification (if update succeeded) - ALWAYS send if update succeeds
        - Cancellation notification (if delete succeeded) - ALWAYS send if delete succeeds
        
        Args:
            state: Current state
        
        Returns:
            "message" if should send, "responder" otherwise
        """
        calendar_output = state.get("agent_outputs", {}).get("calendar_meeting", {})
        
        action = calendar_output.get("action")
        status = calendar_output.get("status")
        success = calendar_output.get("success", False)  # Also check success flag
        
        # Get metrics from state if available
        metrics = state.get("metadata", {}).get("metrics")
        
        # Check if booking succeeded and needs invitation
        # ALWAYS send invitation when booking succeeds (as per requirements)
        if action == "book_event" and (status == "success" or success):
            needs_invitation = calendar_output.get("needs_invitation", True)  # Default to True
            if needs_invitation:
                logger.info("Booking succeeded, routing to message_agent for invitation")
                if metrics:
                    metrics.log_routing_decision("calendar_meeting", "message", "book_meeting", "Sending invitation after successful booking")
                return "message"
            else:
                logger.info("Booking succeeded but invitation not needed (needs_invitation=False)")
                if metrics:
                    metrics.log_routing_decision("calendar_meeting", "responder", "book_meeting", "Invitation not needed")
        
        # Check if update succeeded and needs notification
        # ALWAYS send notification when update succeeds
        if action == "update" and (status == "success" or success):
            needs_notification = calendar_output.get("needs_update_notification", True)  # Default to True
            if needs_notification:
                logger.info("Update succeeded, routing to message_agent for update notification")
                if metrics:
                    metrics.log_routing_decision("calendar_meeting", "message", "update_meeting", "Sending update notification")
                return "message"
            else:
                logger.info("Update succeeded but notification not needed")
                if metrics:
                    metrics.log_routing_decision("calendar_meeting", "responder", "update_meeting", "Notification not needed")
        
        # Check if delete succeeded and needs notification
        # ALWAYS send notification when delete succeeds
        if action == "delete" and (status == "success" or success):
            needs_notification = calendar_output.get("needs_cancellation_notification", True)  # Default to True
            if needs_notification:
                logger.info("Delete succeeded, routing to message_agent for cancellation notice")
                if metrics:
                    metrics.log_routing_decision("calendar_meeting", "message", "delete_meeting", "Sending cancellation notice")
                return "message"
            else:
                logger.info("Delete succeeded but notification not needed")
                if metrics:
                    metrics.log_routing_decision("calendar_meeting", "responder", "delete_meeting", "Notification not needed")
        
        # No message needed, go to responder
        logger.debug("No invitation/notification needed, routing to responder")
        if metrics:
            metrics.log_routing_decision("calendar_meeting", "responder", action, "No message needed")
        return "responder"
    
    def run(self, state: BossChatState) -> BossChatState:
        """
        Execute the graph workflow.
        
        Args:
            state: Initial state
        
        Returns:
            Final state with response
        """
        # Validate state
        if not validate_state(state):
            logger.error("Invalid state, cannot execute graph")
            state["final_response"] = "I encountered an error. Please try again."
            return state
        
        # Initialize metrics
        conversation_id = state.get("conversation_id")
        tenant_id = str(self.tenant.id) if self.tenant else None
        metrics = LangGraphMetrics(conversation_id=conversation_id, tenant_id=tenant_id)
        
        # Store metrics in state metadata
        if "metadata" not in state:
            state["metadata"] = {}
        state["metadata"]["metrics"] = metrics
        
        try:
            # Execute graph
            import time
            start_time = time.time()
            
            final_state = self.graph.invoke(state)
            
            execution_time = time.time() - start_time
            
            # Update metadata with execution time
            final_state["metadata"]["execution_time"] = execution_time
            
            # Count agents executed
            agent_outputs = final_state.get("agent_outputs", {})
            agents_executed = [agent for agent in ["orchestrator", "calendar_meeting", "meeting_minutes", "message", "general", "responder"] 
                             if agent.replace("_", "_") in agent_outputs or 
                             (agent == "orchestrator" and "intent" in final_state)]
            
            # Log workflow completion
            metrics.log_workflow_completion(final_state, len(agents_executed))
            
            logger.info(
                f"Graph execution completed in {execution_time:.2f}s. "
                f"Intent: {final_state.get('intent')}, "
                f"Agents executed: {len(agents_executed)}"
            )
            
            return final_state
        
        except Exception as e:
            logger.error(f"Graph execution failed: {e}", exc_info=True)
            
            # Log error to metrics
            metrics.log_error("graph", "execution_error", str(e), {"exception": e})
            
            # Ensure errors list exists
            if "errors" not in state:
                state["errors"] = []
            
            state["errors"].append({
                "agent": "graph",
                "error": str(e),
                "error_type": "execution_error",
            })
            
            # Set fallback response
            if "final_response" not in state or not state.get("final_response"):
                state["final_response"] = "I encountered an error processing your request. Please try again."
            
            return state


def create_boss_chat_graph(tenant) -> BossChatGraph:
    """
    Factory function to create a BossChatGraph instance.
    
    Args:
        tenant: Tenant instance
    
    Returns:
        BossChatGraph instance
    """
    return BossChatGraph(tenant)


