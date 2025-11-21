"""
Core orchestrator implementation.

Main Orchestrator class that coordinates all agents using LangGraph.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Literal, TypedDict

from django.apps import apps
from django.utils import timezone
from langgraph.graph import END, START, StateGraph

from ..factory import AgentFactory
from .execution import AgentExecutor
from .formatters import ResponseFormatter
from .planning import Planner
from .policy import PolicyEnforcer, ROLE_BOSS_ASSISTANT, ROLE_PUBLIC_ASSISTANT

logger = logging.getLogger(__name__)


class OrchestratorState(TypedDict):
    """
    State structure for the orchestrator workflow.
    
    This state is passed between nodes in the LangGraph workflow.
    """
    
    # Input
    request_id: str
    tenant_id: str
    input_data: dict  # Structured data from Ingestion Agent or Chat Agent
    channel: str  # chat, webhook, email, voice, etc. (chat is primary)
    
    # Planning
    plan: dict | None  # Action plan created by LLM
    selected_agents: list[str] | None  # List of agents to execute
    
    # Execution
    agent_results: dict  # Results from each agent execution
    current_agent: str | None  # Currently executing agent
    
    # Status
    status: Literal["pending", "planning", "executing", "completed", "failed"]
    error: str | None
    started_at: datetime | None
    completed_at: datetime | None
    
    # Policy
    agent_role: str
    capability_policy: dict
    policy_events: list


class Orchestrator:
    """
    Central orchestrator that coordinates all agents.
    
    Uses LangGraph state machine to manage workflow:
    INGESTION → PLANNING → ACTION → REPORTING → COMPLETE
    """
    
    def __init__(self, tenant):
        """
        Initialize orchestrator for a tenant.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
        self.graph = self._build_graph()
        self.planner = Planner(tenant)
    
    def _build_graph(self) -> StateGraph:
        """Build the LangGraph workflow."""
        workflow = StateGraph[OrchestratorState, None, OrchestratorState, OrchestratorState](OrchestratorState)
        
        # Add nodes
        workflow.add_node("planning", self._planning_node)
        workflow.add_node("action", self._action_node)
        workflow.add_node("reporting", self._reporting_node)
        
        # Define edges
        workflow.add_edge(START, "planning")
        workflow.add_edge("planning", "action")
        workflow.add_edge("action", "reporting")
        workflow.add_edge("reporting", END)
        
        return workflow.compile()
    
    def _planning_node(self, state: OrchestratorState) -> OrchestratorState:
        """
        Planning node: Analyzes input and creates action plan.
        
        Uses LLM to determine which agents to invoke and what actions to take.
        """
        logger.info(f"[{state['request_id']}] Planning phase started")
        
        try:
            plan = self.planner.create_plan(state)
            
            state["plan"] = plan
            state["selected_agents"] = plan.get("agents", [])
            state["status"] = "planning"
            
        except Exception as e:
            logger.error(f"[{state['request_id']}] Planning failed: {e}", exc_info=True)
            state["status"] = "failed"
            state["error"] = f"Planning failed: {str(e)}"
        
        return state
    
    def _action_node(self, state: OrchestratorState) -> OrchestratorState:
        """
        Action node: Executes the planned actions using appropriate agents.
        
        Delegates to specific action agents based on the plan.
        Note: Reporting Agent is executed last and only reports final outcome.
        """
        logger.info(f"[{state['request_id']}] Action phase started")
        
        if state.get("status") == "failed":
            return state
        
        state["status"] = "executing"
        state["agent_results"] = {}
        
        # Track policy events (denials) for observability
        if "policy_events" not in state:
            state["policy_events"] = []
        
        selected_agents = state.get("selected_agents", [])
        
        if not selected_agents:
            logger.warning(f"[{state['request_id']}] No agents selected for execution")
            state["status"] = "completed"
            return state
        
        # Initialize policy enforcer
        agent_role = state.get("agent_role", ROLE_PUBLIC_ASSISTANT)
        policy_enforcer = PolicyEnforcer(self.tenant, agent_role)
        executor = AgentExecutor(self.tenant, policy_enforcer)
        
        # Separate reporting agent from other agents
        # Reporting should only run after all other agents complete
        action_agents = [a for a in selected_agents if a not in ["reporting_agent", "reporting"]]
        has_reporting = "reporting_agent" in selected_agents or "reporting" in selected_agents
        
        # Execute action agents first (calendar, email, etc.)
        for agent_name in action_agents:
            try:
                state["current_agent"] = agent_name
                logger.info(f"[{state['request_id']}] Executing agent: {agent_name}")
                
                # For calendar agent, check availability first if preferred times are provided
                if (agent_name == "calendar_agent" or agent_name == "calendar"):
                    result = self._execute_calendar_agent(executor, agent_name, state)
                    state["agent_results"][agent_name] = result
                    
                    # If availability check found no slots, stop here
                    if result.get("suggest_alternatives"):
                        logger.warning(f"[{state['request_id']}] No preferred time slots available, stopping workflow")
                        state["status"] = "completed"
                        return state
                else:
                    # For other agents, execute normally
                    result = executor.execute_agent(agent_name, state)
                    state["agent_results"][agent_name] = result
                
            except PermissionError as e:
                logger.warning(f"[{state['request_id']}] Agent {agent_name} blocked by policy: {e}")
                state["agent_results"][agent_name] = {
                    "success": False,
                    "error": "policy_blocked",
                    "reason": str(e),
                }
            except Exception as e:
                logger.error(f"[{state['request_id']}] Agent {agent_name} failed: {e}", exc_info=True)
                state["agent_results"][agent_name] = {
                    "success": False,
                    "error": str(e),
                }
        
        # Execute reporting agent last with final outcome
        if has_reporting:
            try:
                reporting_agent_name = "reporting_agent" if "reporting_agent" in selected_agents else "reporting"
                state["current_agent"] = reporting_agent_name
                logger.info(f"[{state['request_id']}] Executing reporting agent with final outcome")
                
                # Determine final outcome based on action agent results
                final_outcome = executor.determine_final_outcome(state)
                
                # Execute reporting with final outcome
                result = executor.execute_agent(reporting_agent_name, state, final_outcome=final_outcome)
                state["agent_results"][reporting_agent_name] = result
                
            except PermissionError as e:
                logger.warning(f"[{state['request_id']}] Reporting agent blocked by policy: {e}")
                state["agent_results"][reporting_agent_name] = {
                    "success": False,
                    "error": "policy_blocked",
                    "reason": str(e),
                }
            except Exception as e:
                logger.error(f"[{state['request_id']}] Reporting agent failed: {e}", exc_info=True)
                state["agent_results"][reporting_agent_name] = {
                    "success": False,
                    "error": str(e),
                }
        
        # Store policy events in state
        state["policy_events"] = policy_enforcer.get_policy_events()
        
        state["current_agent"] = None
        state["status"] = "completed"
        logger.info(f"[{state['request_id']}] Action phase completed")
        
        return state
    
    def _execute_calendar_agent(
        self,
        executor: AgentExecutor,
        agent_name: str,
        state: OrchestratorState
    ) -> dict:
        """
        Execute calendar agent with availability check logic.
        
        Args:
            executor: Agent executor
            agent_name: Calendar agent name
            state: Current state
        
        Returns:
            Execution result
        """
        input_data = state.get("input_data", {})
        preferred_times = input_data.get("preferred_times", [])
        calendar_results = state.get("agent_results", {}).get("calendar_agent", {}) or \
                          state.get("agent_results", {}).get("calendar", {})
        availability_checked = calendar_results.get("availability_checked", False)
        
        # First, check availability if not already checked and preferred times exist
        if not availability_checked and preferred_times:
            logger.info(f"[{state['request_id']}] Checking availability for preferred times: {preferred_times}")
            result = executor.execute_agent(agent_name, state)
            
            # Check if availability check found available slots
            if result.get("success") and result.get("suggest_alternatives"):
                # No preferred times available - stop here, don't proceed to booking
                return result
            elif result.get("success") and result.get("availability_checked"):
                # Availability checked and slots are available - proceed to booking
                logger.info(f"[{state['request_id']}] Availability confirmed, proceeding to book meeting")
                # Update state with availability result
                state["agent_results"][agent_name] = result
                # Execute booking
                result = executor.execute_agent(agent_name, state)
                return result
            else:
                # Availability check failed or no result
                logger.warning(f"[{state['request_id']}] Availability check failed or returned no result")
                return result
        else:
            # No preferred times or already checked - proceed directly to booking
            return executor.execute_agent(agent_name, state)
    
    def _reporting_node(self, state: OrchestratorState) -> OrchestratorState:
        """
        Reporting node: Logs execution and prepares summary.
        
        Creates execution log entry and prepares any reporting needed.
        """
        logger.info(f"[{state['request_id']}] Reporting phase started")
        
        try:
            # Log execution to database
            self._log_execution(state)
            
            state["completed_at"] = timezone.now()
            state["status"] = "completed"
            
            logger.info(f"[{state['request_id']}] Orchestration completed successfully")
            
        except Exception as e:
            logger.error(f"[{state['request_id']}] Reporting failed: {e}", exc_info=True)
            # Don't fail the whole workflow if reporting fails
            state["status"] = "completed"
        
        return state
    
    def _log_execution(self, state: OrchestratorState):
        """Log execution to AgentExecution model."""
        try:
            AgentExecution = apps.get_model('tenancy', 'AgentExecution')
            
            AgentExecution.objects.create(
                tenant=self.tenant,
                name=f"Orchestration: {state.get('request_id')}",
                agent_type="orchestrator",
                status=state.get("status", "completed"),
                correlation_id=state.get("request_id"),
                input_payload=state.get("input_data", {}),
                output_payload={
                    "plan": state.get("plan"),
                    "agent_results": state.get("agent_results", {}),
                    "policy_events": state.get("policy_events", []),
                },
                error=state.get("error") or "",
                started_at=state.get("started_at"),
                completed_at=state.get("completed_at") or timezone.now(),
                agent_role=state.get("agent_role", ROLE_PUBLIC_ASSISTANT),
            )
        except Exception as e:
            logger.error(f"Failed to log execution: {e}", exc_info=True)
    
    def _load_capability_policy_data(self, agent_role: str) -> dict:
        """
        Load the capability policy for a role with safe defaults.
        
        Args:
            agent_role: Role to load policy for
        
        Returns:
            Policy data dictionary
        """
        policy_enforcer = PolicyEnforcer(self.tenant, agent_role)
        return policy_enforcer.get_policy_data()
    
    def _maybe_check_availability_inline(
        self,
        preferred_times: list[str],
        capability_policy: dict,
        agent_role: str,
        duration_minutes: int,
    ) -> str | None:
        """
        Check availability inline (for query responses).
        
        Args:
            preferred_times: List of preferred time strings
            capability_policy: Policy data
            agent_role: Agent role
            duration_minutes: Meeting duration
        
        Returns:
            Formatted availability response or None
        """
        if not preferred_times:
            return None
        
        # Check policy
        policy_enforcer = PolicyEnforcer(self.tenant, agent_role)
        allowed, error_msg = policy_enforcer.check_scope("calendar_agent", "calendar.freeBusy.read")
        if not allowed:
            logger.info(f"Availability check blocked by policy: {error_msg}")
            return "\n\n⚠️ I'm not allowed to check the calendar right now. Please contact support for assistance."
        
        try:
            calendar_agent = AgentFactory.create_agent("calendar", tenant=self.tenant)
            calendar_context = {
                "calendar_routing": {"use_restricted": agent_role != ROLE_BOSS_ASSISTANT},
                "agent_role": agent_role,
            }
            availability_result = calendar_agent.execute(
                {
                    "action": "check_availability",
                    "preferred_times": preferred_times,
                    "duration_minutes": duration_minutes,
                },
                context=calendar_context,
            )
            if availability_result.get("success"):
                available_slots = availability_result.get("available_slots", [])
                return ResponseFormatter.format_availability_response(available_slots)
            return "\n\n⚠️ I couldn't check the calendar right now, but I'm ready to help you book once it's accessible."
        except Exception as e:
            logger.warning(f"Inline availability check failed: {e}", exc_info=True)
            return "\n\n⚠️ I couldn't check the calendar right now, but I'm ready to help you book once it's accessible."
    
    def execute(self, input_data: dict, channel: str = "chat") -> dict:
        """
        Execute the orchestrator workflow.
        
        Args:
            input_data: Raw input data (for chat: {"message": "...", ...})
            channel: Source channel (chat, webhook, email, voice, etc.)
        
        Returns:
            Execution result with status and outputs
        """
        request_id = str(uuid.uuid4())
        # Preserve requested agent role early
        requested_agent_role = (input_data or {}).get("agent_role")
        
        capability_policy_data: dict | None = None
        
        # If channel is chat, process through Chat Agent first
        if channel == "chat":
            try:
                chat_agent = AgentFactory.create_agent(
                    "chat",
                    tenant=self.tenant,
                    conversation_id=input_data.get("conversation_id"),
                )
                chat_result = chat_agent.execute(input_data)
                
                if not chat_result.get("success"):
                    return {
                        "success": False,
                        "request_id": request_id,
                        "status": "failed",
                        "error": chat_result.get("error", "Chat agent failed"),
                        "chat_response": chat_result.get("response"),
                    }
                
                # Use structured data from chat agent
                structured_data = chat_result.get("structured_data", {})
                structured_data["conversation_id"] = chat_result.get("conversation_id")
                
                # Resolve role immediately for policy enforcement
                agent_role = structured_data.get("agent_role") or requested_agent_role or ROLE_PUBLIC_ASSISTANT
                structured_data["agent_role"] = agent_role
                capability_policy_data = self._load_capability_policy_data(agent_role)
                
                # Check intent - if it's just a query, return the response without booking
                intent = structured_data.get("intent", "book_meeting")
                if intent in ["query", "check_availability"]:
                    # User is just asking, not booking
                    availability_response = None
                    
                    # Check availability for any mentioned times
                    preferred_times = structured_data.get("preferred_times", [])
                    if not preferred_times:
                        # Try to extract time from the message
                        message = input_data.get("message", "").lower()
                        if "tomorrow" in message:
                            if "2pm" in message or "2 pm" in message:
                                preferred_times = ["tomorrow 2pm"]
                            elif "3pm" in message or "3 pm" in message:
                                preferred_times = ["tomorrow 3pm"]
                            else:
                                preferred_times = ["tomorrow"]
                    
                    if preferred_times:
                        availability_response = self._maybe_check_availability_inline(
                            preferred_times=preferred_times,
                            capability_policy=capability_policy_data,
                            agent_role=agent_role,
                            duration_minutes=structured_data.get("duration_minutes", 30) or 30,
                        )
                    
                    final_response = chat_result.get("response", "")
                    if availability_response:
                        final_response += availability_response
                    
                    return {
                        "success": True,
                        "request_id": request_id,
                        "status": "query_answered",
                        "chat_response": final_response,
                        "conversation_id": chat_result.get("conversation_id"),
                        "intent": intent,
                    }
                
                # If chat agent needs more info, return early
                if chat_result.get("needs_more_info", True) or not structured_data.get("ready_for_booking", False):
                    availability_response = None
                    preferred_times = structured_data.get("preferred_times", [])
                    if preferred_times:
                        availability_response = self._maybe_check_availability_inline(
                            preferred_times=preferred_times,
                            capability_policy=capability_policy_data,
                            agent_role=agent_role,
                            duration_minutes=structured_data.get("duration_minutes", 30) or 30,
                        )
                    final_resp = chat_result.get("response", "")
                    if availability_response:
                        final_resp += availability_response
                    return {
                        "success": True,
                        "request_id": request_id,
                        "status": "needs_more_info",
                        "chat_response": final_resp,
                        "conversation_id": chat_result.get("conversation_id"),
                    }
                
                input_data = structured_data
                
            except Exception as e:
                logger.error(f"[{request_id}] Chat agent failed: {e}", exc_info=True)
                return {
                    "success": False,
                    "request_id": request_id,
                    "status": "failed",
                    "error": f"Chat processing failed: {str(e)}",
                }
        
        elif channel == "webhook":
            # For webhooks, structure the data directly
            structured_data = {
                "intent": "book_meeting",
                "contact_name": input_data.get("name") or input_data.get("contact_name"),
                "contact_email": input_data.get("email") or input_data.get("contact_email"),
                "contact_phone": input_data.get("phone") or input_data.get("contact_phone"),
                "meeting_purpose": input_data.get("purpose") or input_data.get("message") or input_data.get("subject"),
                "preferred_times": input_data.get("preferred_times", []),
                "ready_for_booking": bool(input_data.get("email") and input_data.get("name")),
            }
            input_data = structured_data
        else:
            # For other channels, assume input_data is already structured
            structured_data = input_data
        
        agent_role = structured_data.get("agent_role") or requested_agent_role or ROLE_PUBLIC_ASSISTANT
        structured_data["agent_role"] = agent_role
        if capability_policy_data is None:
            capability_policy_data = self._load_capability_policy_data(agent_role)
        
        initial_state: OrchestratorState = {
            "request_id": request_id,
            "tenant_id": str(self.tenant.id),
            "input_data": structured_data,
            "channel": channel,
            "plan": None,
            "selected_agents": None,
            "agent_results": {},
            "current_agent": None,
            "status": "pending",
            "error": None,
            "started_at": timezone.now(),
            "completed_at": None,
            "agent_role": agent_role,
            "capability_policy": capability_policy_data,
            "policy_events": [],
        }
        
        logger.info(f"[{request_id}] Starting orchestration for tenant {self.tenant.id}")
        
        try:
            # Run the graph
            final_state = self.graph.invoke(initial_state)
            
            # If channel is chat, generate a final response to inform the user
            chat_response = None
            if channel == "chat":
                chat_response = ResponseFormatter.format_chat_response(
                    final_state,
                    structured_data.get("conversation_id")
                )
            
            return {
                "success": final_state.get("status") == "completed",
                "request_id": request_id,
                "status": final_state.get("status"),
                "plan": final_state.get("plan"),
                "agent_results": final_state.get("agent_results", {}),
                "error": final_state.get("error"),
                "conversation_id": structured_data.get("conversation_id"),
                "chat_response": chat_response,
            }
            
        except Exception as e:
            logger.error(f"[{request_id}] Orchestration failed: {e}", exc_info=True)
            return {
                "success": False,
                "request_id": request_id,
                "status": "failed",
                "error": str(e),
            }

