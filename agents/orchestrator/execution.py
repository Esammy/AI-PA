"""
Execution logic for orchestrator.

Handles agent execution and coordination.
"""
import logging
from typing import Dict, Optional

from ..factory import AgentFactory
from .policy import PolicyEnforcer, ROLE_BOSS_ASSISTANT, ROLE_PUBLIC_ASSISTANT

logger = logging.getLogger(__name__)


class AgentExecutor:
    """
    Handles execution of individual agents.
    
    Coordinates agent calls with policy enforcement.
    """
    
    def __init__(self, tenant, policy_enforcer: PolicyEnforcer):
        """
        Initialize executor.
        
        Args:
            tenant: Tenant instance
            policy_enforcer: Policy enforcer instance
        """
        self.tenant = tenant
        self.policy_enforcer = policy_enforcer
    
    def execute_agent(
        self,
        agent_name: str,
        state: Dict,
        final_outcome: Optional[Dict] = None
    ) -> Dict:
        """
        Execute a specific agent.
        
        Args:
            agent_name: Name of the agent to execute
            state: Current orchestrator state
            final_outcome: For reporting_agent, the final outcome to report
        
        Returns:
            Agent execution result
        """
        logger.info(f"[{state.get('request_id')}] Executing {agent_name}")
        
        try:
            # Normalize agent name (remove _agent suffix if present)
            normalized_name = agent_name.replace("_agent", "")
            
            # Create agent instance
            agent = AgentFactory.create_agent(normalized_name, tenant=self.tenant)
            
            # Prepare input data for agent
            input_data = state.get("input_data", {})
            agent_role = input_data.get("agent_role") or state.get("agent_role") or ROLE_PUBLIC_ASSISTANT
            
            # Build agent input based on agent type
            agent_input = self._build_agent_input(
                agent_name,
                input_data,
                state,
                agent_role,
                final_outcome
            )
            
            # Execute agent
            calendar_routing = {
                "use_restricted": (agent_role != ROLE_BOSS_ASSISTANT)
            }
            result = agent.execute(agent_input, context={
                "state": state,
                "agent_role": agent_role,
                "policy": self.policy_enforcer.get_policy_data(),
                "calendar_routing": calendar_routing,
            })
            
            # Post-process results
            if agent_input.get("action") == "check_availability" and result.get("success"):
                result = self._process_availability_result(result, state)
            
            return result
            
        except Exception as e:
            logger.error(f"[{state.get('request_id')}] Agent {agent_name} execution failed: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "agent": agent_name,
            }
    
    def _build_agent_input(
        self,
        agent_name: str,
        input_data: Dict,
        state: Dict,
        agent_role: str,
        final_outcome: Optional[Dict] = None
    ) -> Dict:
        """
        Build input for specific agent type.
        
        Args:
            agent_name: Name of agent
            input_data: Input data from state
            state: Current state
            agent_role: Agent role
            final_outcome: Optional final outcome for reporting agent
        
        Returns:
            Agent input dictionary
        """
        # Reporting agent
        if (agent_name == "reporting_agent" or agent_name == "reporting") and final_outcome:
            # Policy check for reporting
            required_scope = "reporting.notify:any" if agent_role == ROLE_BOSS_ASSISTANT else "reporting.notify:minimal"
            self.policy_enforcer.enforce_scope(agent_name, required_scope)
            
            return {
                "final_outcome": final_outcome,
                "channel": input_data.get("notification_channel"),
            }
        
        # Calendar agent
        elif agent_name == "calendar_agent" or agent_name == "calendar":
            return self._build_calendar_input(input_data, state, agent_name, agent_role)
        
        # Email agent
        elif agent_name == "email_agent" or agent_name == "email":
            return self._build_email_input(input_data, state, agent_name, agent_role)
        
        # Default
        else:
            return input_data
    
    def _build_calendar_input(
        self,
        input_data: Dict,
        state: Dict,
        agent_name: str,
        agent_role: str
    ) -> Dict:
        """Build input for calendar agent."""
        # Check if we've already checked availability
        calendar_results = state.get("agent_results", {}).get("calendar_agent", {}) or \
                          state.get("agent_results", {}).get("calendar", {})
        availability_checked = calendar_results.get("availability_checked", False)
        
        if not availability_checked and input_data.get("preferred_times"):
            # First, check availability
            self.policy_enforcer.enforce_scope(agent_name, "calendar.freeBusy.read")
            
            return {
                "action": "check_availability",
                "preferred_times": input_data.get("preferred_times", []),
                "duration_minutes": input_data.get("duration_minutes", 30),
            }
        else:
            # Book the meeting (availability already checked or no preferred times)
            required_scope = "calendar.events.insert:primary" if agent_role == ROLE_BOSS_ASSISTANT \
                           else "calendar.events.insert:public_bookings"
            self.policy_enforcer.enforce_scope(agent_name, required_scope)
            
            return {
                "action": "book_meeting",
                "contact_name": input_data.get("contact_name"),
                "contact_email": input_data.get("contact_email"),
                "contact_phone": input_data.get("contact_phone"),
                "meeting_purpose": input_data.get("meeting_purpose", "Meeting"),
                "preferred_times": input_data.get("preferred_times", []),
                "duration_minutes": input_data.get("duration_minutes", 30),
            }
    
    def _build_email_input(
        self,
        input_data: Dict,
        state: Dict,
        agent_name: str,
        agent_role: str
    ) -> Dict:
        """Build input for email agent."""
        # Get meeting details from calendar agent result if available
        calendar_result = state.get("agent_results", {}).get("calendar_agent", {}) or \
                         state.get("agent_results", {}).get("calendar", {})
        meeting_details = calendar_result.get("meeting_details", {})
        
        # Policy check: email send scope
        required_email_scope = "email.send:any" if agent_role == ROLE_BOSS_ASSISTANT \
                              else "email.send:confirmation_only"
        self.policy_enforcer.enforce_scope(agent_name, required_email_scope)
        
        return {
            "action": "send_confirmation",
            "to_email": input_data.get("contact_email"),
            "contact_name": input_data.get("contact_name", "Guest"),
            "meeting_details": meeting_details,
        }
    
    def _process_availability_result(self, result: Dict, state: Dict) -> Dict:
        """
        Process availability check results.
        
        Args:
            result: Raw availability result
            state: Current state
        
        Returns:
            Processed result with flags
        """
        available_slots = result.get("available_slots", [])
        
        # Check if any preferred time is available
        available_preferred = [slot for slot in available_slots if slot.get("available") is True]
        
        if available_preferred:
            # At least one preferred time is available - mark as checked and proceed to booking
            result["availability_checked"] = True
            result["available_slots"] = available_slots
            logger.info(f"[{state.get('request_id')}] Found {len(available_preferred)} available time slot(s)")
        else:
            # No preferred times available - suggest alternatives
            result["availability_checked"] = True
            result["available_slots"] = available_slots
            result["suggest_alternatives"] = True
            logger.warning(f"[{state.get('request_id')}] No preferred time slots available")
        
        return result
    
    def determine_final_outcome(self, state: Dict) -> Dict:
        """
        Determine the final outcome based on agent results.
        
        Args:
            state: Current state with agent results
        
        Returns:
            Dictionary with success status and details for reporting
        """
        agent_results = state.get("agent_results", {})
        
        # Check if calendar agent succeeded (primary indicator of meeting booked)
        calendar_result = agent_results.get("calendar_agent", {}) or agent_results.get("calendar", {})
        calendar_success = calendar_result.get("success", False)
        
        # Extract meeting details if available
        meeting_details = calendar_result.get("meeting_details", {})
        
        if calendar_success and meeting_details:
            return {
                "success": True,
                "status": "meeting_booked",
                "message": "Meeting booked successfully",
                "meeting_details": meeting_details,
                "contact_info": state.get("input_data", {}).get("contact_name", "Unknown"),
            }
        else:
            # Determine reason for failure
            error = calendar_result.get("error", "Unknown error")
            return {
                "success": False,
                "status": "meeting_not_booked",
                "message": f"Meeting booking failed: {error}",
                "error": error,
                "contact_info": state.get("input_data", {}).get("contact_name", "Unknown"),
            }

