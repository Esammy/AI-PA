"""
Orchestrator Agent - Central coordinator for all agents.

Uses LangGraph to manage state and coordinate agent workflows.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Annotated, Literal, TypedDict

from django.apps import apps
from django.utils import timezone
from langgraph.graph import END, START, StateGraph

from llm.factory import LLMProviderFactory

from .factory import AgentFactory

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
            # Get LLM response for planning
            prompt = self._create_planning_prompt(state)
            
            response = LLMProviderFactory.generate_with_tracking(
                prompt=prompt,
                tenant=self.tenant,
                system_prompt=self._get_system_prompt(),
                temperature=0.7,
            )

            # Parse LLM response to extract plan
            # For now, we'll use a simple structure
            # In production, you'd want more sophisticated parsing
            plan = self._parse_plan(response.content, state)
            
            state["plan"] = plan
            state["selected_agents"] = plan.get("agents", [])
            state["status"] = "planning"
            
            logger.info(f"[{state['request_id']}] Planning complete: {plan}")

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
                    input_data = state.get("input_data", {})
                    preferred_times = input_data.get("preferred_times", [])
                    calendar_results = state.get("agent_results", {}).get("calendar_agent", {}) or state.get("agent_results", {}).get("calendar", {})
                    availability_checked = calendar_results.get("availability_checked", False)
                    
                    # First, check availability if not already checked and preferred times exist
                    if not availability_checked and preferred_times:
                        logger.info(f"[{state['request_id']}] Checking availability for preferred times: {preferred_times}")
                        result = self._execute_agent(agent_name, state)
                        state["agent_results"][agent_name] = result
                        
                        # Check if availability check found available slots
                        if result.get("success") and result.get("suggest_alternatives"):
                            # No preferred times available - stop here, don't proceed to booking
                            logger.warning(f"[{state['request_id']}] No preferred time slots available, stopping workflow")
                            state["status"] = "completed"
                            return state
                        elif result.get("success") and result.get("availability_checked"):
                            # Availability checked and slots are available - proceed to booking
                            logger.info(f"[{state['request_id']}] Availability confirmed, proceeding to book meeting")
                            # Execute booking
                            result = self._execute_agent(agent_name, state)
                            state["agent_results"][agent_name] = result
                        else:
                            # Availability check failed or no result
                            logger.warning(f"[{state['request_id']}] Availability check failed or returned no result")
                    else:
                        # No preferred times or already checked - proceed directly to booking
                        result = self._execute_agent(agent_name, state)
                        state["agent_results"][agent_name] = result
                else:
                    # For other agents, execute normally
                    result = self._execute_agent(agent_name, state)
                    state["agent_results"][agent_name] = result
                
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
                final_outcome = self._determine_final_outcome(state)
                
                # Execute reporting with final outcome
                result = self._execute_agent(reporting_agent_name, state, final_outcome=final_outcome)
                state["agent_results"][reporting_agent_name] = result
                
            except Exception as e:
                reporting_agent_name = "reporting_agent" if "reporting_agent" in selected_agents else "reporting"
                logger.error(f"[{state['request_id']}] Reporting agent failed: {e}", exc_info=True)
                state["agent_results"][reporting_agent_name] = {
                    "success": False,
                    "error": str(e),
                }

        state["current_agent"] = None
        state["status"] = "completed"
        logger.info(f"[{state['request_id']}] Action phase completed")

        return state

    def _determine_final_outcome(self, state: OrchestratorState) -> dict:
        """
        Determine the final outcome based on agent results.
        
        Returns:
            dict with success status and details for reporting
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
                "message": f"Meeting booked successfully",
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

    def _create_planning_prompt(self, state: OrchestratorState) -> str:
        """Create prompt for LLM planning phase."""
        input_data = state.get("input_data", {})
        channel = state.get("channel", "unknown")

        prompt = f"""You are an AI orchestrator that decides which agents to use for a task.

            Input Channel: {channel}
            Input Data: {input_data}

            Available Agents:
            - calendar_agent: For checking availability and booking appointments
            - email_agent: For sending confirmation emails and invites
            - reporting_agent: For notifying the boss via WhatsApp/Slack/Telegram

            Based on the input, determine:
            1. Which agents should be invoked (list of agent names)
            2. What actions each agent should take
            3. The order of execution

            Respond in JSON format:
            {{
                "agents": ["agent1", "agent2"],
                "actions": {{
                    "agent1": "action description",
                    "agent2": "action description"
                }},
                "reasoning": "Why these agents were selected"
            }}
            """

        return prompt

    def _parse_plan(self, llm_response: str, state: OrchestratorState) -> dict:
        """
        Parse LLM response into structured plan.
        
        For now, uses simple parsing. In production, use structured output.
        """
        import json
        import re

        # Try to extract JSON from response
        json_match = re.search(r'\{.*\}', llm_response, re.DOTALL)
        if json_match:
            try:
                plan = json.loads(json_match.group())
                return plan
            except json.JSONDecodeError:
                pass

        # Fallback: create basic plan based on input
        channel = state.get("channel", "")
        input_data = state.get("input_data", {})

        # Simple rule-based planning as fallback
        agents = []
        intent = input_data.get("intent", "").lower()
        message = str(input_data.get("message", "")).lower()
        
        # For meeting booking requests
        if intent == "book_meeting" or "meeting" in message or "schedule" in message or "appointment" in message:
            agents = ["calendar_agent", "email_agent", "reporting_agent"]
        # For calendar-related queries
        elif "calendar" in message or "availability" in message:
            agents = ["calendar_agent"]
        # For email-related tasks
        elif "email" in message and "send" in message:
            agents = ["email_agent"]
        # Default: if channel is chat, assume meeting booking
        elif channel == "chat":
            agents = ["calendar_agent", "email_agent", "reporting_agent"]

        return {
            "agents": agents,
            "actions": {agent: "Execute based on input" for agent in agents},
            "reasoning": "Fallback plan based on input analysis",
        }

    def _execute_agent(self, agent_name: str, state: OrchestratorState, final_outcome: dict | None = None) -> dict:
        """
        Execute a specific agent.
        
        Args:
            agent_name: Name of the agent to execute
            state: Current orchestrator state
            final_outcome: For reporting_agent, the final outcome to report
        
        Returns:
            Agent execution result
        """
        logger.info(f"[{state['request_id']}] Executing {agent_name}")
        
        try:
            # Normalize agent name (remove _agent suffix if present)
            normalized_name = agent_name.replace("_agent", "")
            
            # Create agent instance
            agent = AgentFactory.create_agent(normalized_name, tenant=self.tenant)
            
            # Prepare input data for agent
            input_data = state.get("input_data", {})
            agent_role = input_data.get("agent_role") or state.get("agent_role") or "public_assistant"
            policy = state.get("capability_policy") or {}

            def is_allowed(scope: str) -> bool:
                allowed = set(policy.get("allowed_tools", []))
                # Log effective policy for traceability
                try:
                    logger.info(f"[{state.get('request_id')}] Role={agent_role} allowed_tools={list(allowed)} checking={scope}")
                except Exception:
                    pass
                # Hard-allow minimal public booking scopes for non-boss roles
                if agent_role != "boss_assistant":
                    MIN_PUBLIC = {
                        "calendar.freeBusy.read",
                        "calendar.events.insert:public_bookings",
                        "email.send:confirmation_only",
                    }
                    if scope in MIN_PUBLIC:
                        return True
                return scope in allowed

            def record_denial(scope: str, reason: str):
                try:
                    state.setdefault("policy_events", []).append({
                        "agent": agent_name,
                        "scope": scope,
                        "reason": reason,
                    })
                except Exception:
                    pass
            
            # For reporting agent, use final outcome
            if (agent_name == "reporting_agent" or agent_name == "reporting") and final_outcome:
                # Policy check for reporting
                required_scope = "reporting.notify:any" if agent_role == "boss_assistant" else "reporting.notify:minimal"
                if not is_allowed(required_scope):
                    record_denial(required_scope, "Reporting not allowed by policy")
                    return {"success": False, "error": "policy_blocked", "reason": f"{required_scope} not allowed"}

                agent_input = {
                    "final_outcome": final_outcome,
                    "channel": input_data.get("notification_channel"),  # From preferences
                }
            # For calendar agent, check if we need to check availability first or book directly
            elif agent_name == "calendar_agent" or agent_name == "calendar":
                # Check if we've already checked availability
                calendar_results = state.get("agent_results", {}).get("calendar_agent", {}) or state.get("agent_results", {}).get("calendar", {})
                availability_checked = calendar_results.get("availability_checked", False)
                
                if not availability_checked and input_data.get("preferred_times"):
                    # First, check availability
                    # Policy check: free/busy read
                    if not is_allowed("calendar.freeBusy.read"):
                        record_denial("calendar.freeBusy.read", "Availability check blocked")
                        return {"success": False, "error": "policy_blocked", "reason": "calendar.freeBusy.read not allowed"}
                    agent_input = {
                        "action": "check_availability",
                        "preferred_times": input_data.get("preferred_times", []),
                        "duration_minutes": input_data.get("duration_minutes", 30),
                    }
                else:
                    # Book the meeting (availability already checked or no preferred times)
                    # Policy check: insert scope based on role
                    required_scope = "calendar.events.insert:primary" if agent_role == "boss_assistant" else "calendar.events.insert:public_bookings"
                    if not is_allowed(required_scope):
                        record_denial(required_scope, "Booking blocked")
                        return {"success": False, "error": "policy_blocked", "reason": f"{required_scope} not allowed"}
                    agent_input = {
                        "action": "book_meeting",
                        "contact_name": input_data.get("contact_name"),
                        "contact_email": input_data.get("contact_email"),
                        "contact_phone": input_data.get("contact_phone"),
                        "meeting_purpose": input_data.get("meeting_purpose", "Meeting"),
                        "preferred_times": input_data.get("preferred_times", []),
                        "duration_minutes": input_data.get("duration_minutes", 30),
                    }
            # For email agent, prepare email data
            elif agent_name == "email_agent" or agent_name == "email":
                # Get meeting details from calendar agent result if available
                calendar_result = state.get("agent_results", {}).get("calendar_agent", {}) or state.get("agent_results", {}).get("calendar", {})
                meeting_details = calendar_result.get("meeting_details", {})

                # Policy check: email send scope
                # Boss may have email.send:any; public may have email.send:confirmation_only
                required_email_scope = "email.send:any"
                if agent_role != "boss_assistant":
                    required_email_scope = "email.send:confirmation_only"
                if not is_allowed(required_email_scope):
                    record_denial(required_email_scope, "Email send blocked")
                    return {"success": False, "error": "policy_blocked", "reason": f"{required_email_scope} not allowed"}

                agent_input = {
                    "action": "send_confirmation",
                    "to_email": input_data.get("contact_email"),
                    "contact_name": input_data.get("contact_name", "Guest"),
                    "meeting_details": meeting_details,
                }
            else:
                agent_input = input_data
            
            # Execute agent
            # Build execution context with role and routing hints
            calendar_routing = {
                "use_restricted": (agent_role != "boss_assistant")
            }
            result = agent.execute(agent_input, context={
                "state": state,
                "agent_role": agent_role,
                "policy": policy,
                "calendar_routing": calendar_routing,
            })
            
            # If this was an availability check, process the results
            if agent_input.get("action") == "check_availability" and result.get("success"):
                available_slots = result.get("available_slots", [])
                # Check if any preferred time is available
                available_preferred = [slot for slot in available_slots if slot.get("available") is True]
                
                if available_preferred:
                    # At least one preferred time is available - mark as checked and proceed to booking
                    result["availability_checked"] = True
                    result["available_slots"] = available_slots
                    logger.info(f"[{state['request_id']}] Found {len(available_preferred)} available time slot(s)")
                else:
                    # No preferred times available - suggest alternatives
                    result["availability_checked"] = True
                    result["available_slots"] = available_slots
                    result["suggest_alternatives"] = True
                    logger.warning(f"[{state['request_id']}] No preferred time slots available")
            
            return result
            
        except Exception as e:
            logger.error(f"[{state['request_id']}] Agent {agent_name} execution failed: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "agent": agent_name,
            }

    def _get_system_prompt(self) -> str:
        """Get system prompt for LLM."""
        return """You are an intelligent orchestrator that coordinates AI agents.
                    Your job is to analyze incoming requests and determine which agents should handle them.
                    Be precise and efficient in your planning."""

    def _generate_final_chat_response(self, final_state: OrchestratorState, conversation_id: str | None = None) -> str | None:
        """
        Generate a final chat response to inform the user about the booking result.
        
        Args:
            final_state: Final state from orchestrator execution
            conversation_id: Optional conversation ID to continue the conversation
            
        Returns:
            User-friendly response message or None
        """
        try:
            agent_results = final_state.get("agent_results", {})
            calendar_result = agent_results.get("calendar_agent", {}) or agent_results.get("calendar", {})
            email_result = agent_results.get("email_agent", {}) or agent_results.get("email", {})
            
            # Check if meeting was booked successfully
            meeting_booked = calendar_result.get("success", False)
            meeting_details = calendar_result.get("meeting_details", {})
            
            # Check if availability was checked but no slots available
            if calendar_result.get("suggest_alternatives"):
                available_slots = calendar_result.get("available_slots", [])
                message = "I checked your calendar, but unfortunately the time slots you requested are not available.\n\n"
                message += "📅 Availability Check Results:\n"
                for slot in available_slots:
                    time_display = slot.get("formatted_time") or slot.get("time", "Unknown time")
                    if slot.get("available") is False:
                        message += f"- {time_display}: ❌ Busy (already has a meeting)\n"
                    elif slot.get("available") is True:
                        message += f"- {time_display}: ✅ Available\n"
                    else:
                        message += f"- {time_display}: ❓ Could not check\n"
                message += "\nPlease choose a different time, or I can suggest some available slots for you."
                return message
            
            if meeting_booked and meeting_details:
                # Format meeting details for user
                contact_name = meeting_details.get("contact_name", "you")
                # Use formatted time if available, otherwise parse from ISO string
                formatted_time = meeting_details.get("formatted_start_time")
                if not formatted_time:
                    start_time = meeting_details.get("start_time", "")
                    try:
                        from datetime import datetime
                        if start_time:
                            dt = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
                            # Format as readable date/time
                            formatted_time = dt.strftime("%A, %B %d at %I:%M %p")
                    except:
                        formatted_time = start_time
                
                title = meeting_details.get("title", "Meeting")
                
                # Build success message
                message = f"Great news, {contact_name}! Your meeting has been successfully booked.\n\n"
                message += f"📅 Meeting Details:\n"
                message += f"- Title: {title}\n"
                message += f"- Date & Time: {formatted_time}\n"
                
                # Add email status
                if email_result.get("success"):
                    message += f"\n✅ A confirmation email has been sent to your email address."
                else:
                    message += f"\n⚠️ Note: We couldn't send a confirmation email, but your meeting is confirmed in the calendar."
                
                message += f"\n\nWe look forward to meeting with you!"
                
                # Update conversation with this final message
                if conversation_id:
                    try:
                        from tenancy.models import Conversation
                        conversation = Conversation.objects.for_tenant(self.tenant).get(id=conversation_id)
                        current_transcript = conversation.transcript or ""
                        new_transcript = f"{current_transcript}\n\nAssistant: {message}"
                        conversation.transcript = new_transcript
                        conversation.save(update_fields=['transcript'])
                    except Exception as e:
                        logger.warning(f"Failed to update conversation transcript: {e}")
                
                return message
            else:
                # Meeting booking failed
                error = calendar_result.get("error", "Unknown error")
                message = f"I'm sorry, but I wasn't able to book your meeting. {error}\n\n"
                message += "Please try again or contact support if the issue persists."
                
                # Update conversation
                if conversation_id:
                    try:
                        from tenancy.models import Conversation
                        conversation = Conversation.objects.for_tenant(self.tenant).get(id=conversation_id)
                        current_transcript = conversation.transcript or ""
                        new_transcript = f"{current_transcript}\n\nAssistant: {message}"
                        conversation.transcript = new_transcript
                        conversation.save(update_fields=['transcript'])
                    except Exception as e:
                        logger.warning(f"Failed to update conversation transcript: {e}")
                
                return message
                
        except Exception as e:
            logger.error(f"Failed to generate final chat response: {e}", exc_info=True)
            return None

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
                error=state.get("error") or "",  # Use empty string instead of None
                started_at=state.get("started_at"),
                completed_at=state.get("completed_at") or timezone.now(),
                agent_role=state.get("agent_role") or (state.get("input_data", {}) or {}).get("agent_role") or "public_assistant",
            )
        except Exception as e:
            logger.error(f"Failed to log execution: {e}", exc_info=True)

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
        # Preserve requested agent role early (important before we overwrite input_data)
        requested_agent_role = (input_data or {}).get("agent_role")
        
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
                # Ensure agent_role propagates from request into structured data
                if requested_agent_role and not structured_data.get("agent_role"):
                    structured_data["agent_role"] = requested_agent_role
                
                # Check intent - if it's just a query, return the response without booking
                intent = structured_data.get("intent", "book_meeting")
                if intent in ["query", "check_availability"]:
                    # User is just asking, not booking - return response and check availability if requested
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
                        # Check availability and add to response
                        try:
                            from agents.calendar_agent import CalendarAgent
                            calendar_agent = CalendarAgent(tenant=self.tenant)
                            availability_result = calendar_agent.execute({
                                "action": "check_availability",
                                "preferred_times": preferred_times,
                                "duration_minutes": 30,  # Default 30 minutes
                            })
                            if availability_result.get("success"):
                                available_slots = availability_result.get("available_slots", [])
                                if available_slots:
                                    availability_response = "\n\n📅 Availability Check:\n"
                                    for slot in available_slots:
                                        if slot.get("available") is True:
                                            status = "✅ Available"
                                        elif slot.get("available") is False:
                                            status = "❌ Busy (already has a meeting)"
                                        else:
                                            status = "❓ Could not check"
                                        
                                        time_display = slot.get("formatted_time") or slot.get("time", "Unknown time")
                                        availability_response += f"- {time_display}: {status}\n"
                        except Exception as e:
                            logger.warning(f"Failed to check availability: {e}")
                            availability_response = "\n\n⚠️ I couldn't check the calendar right now, but I can help you book a meeting if you'd like."
                    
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
                
                # If chat agent needs more info, add availability check if times present, then return early
                if chat_result.get("needs_more_info", True) or not structured_data.get("ready_for_booking", False):
                    availability_response = None
                    preferred_times = structured_data.get("preferred_times", [])
                    if preferred_times:
                        try:
                            from agents.calendar_agent import CalendarAgent
                            calendar_agent = CalendarAgent(tenant=self.tenant)
                            availability_result = calendar_agent.execute({
                                "action": "check_availability",
                                "preferred_times": preferred_times,
                                "duration_minutes": 30,
                            })
                            if availability_result.get("success"):
                                available_slots = availability_result.get("available_slots", [])
                                if available_slots:
                                    availability_response = "\n\n📅 Availability Check:\n"
                                    for slot in available_slots:
                                        if slot.get("available") is True:
                                            status_label = "✅ Available"
                                        elif slot.get("available") is False:
                                            status_label = "❌ Busy (already has a meeting)"
                                        else:
                                            status_label = "❓ Could not check"
                                        time_display = slot.get("formatted_time") or slot.get("time", "Unknown time")
                                        availability_response += f"- {time_display}: {status_label}\n"
                        except Exception as e:
                            logger.warning(f"Failed to check availability (needs_more_info path): {e}")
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
            # For webhooks, structure the data directly here
            # (Webhook views should do this before calling orchestrator, but this is a fallback)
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
        
        # Resolve agent_role and capability policy
        agent_role = (structured_data or {}).get("agent_role") or input_data.get("agent_role") or "public_assistant"
        # Load CapabilityPolicy for tenant + role
        capability_policy_data = {}
        try:
            CapabilityPolicy = apps.get_model('tenancy', 'CapabilityPolicy')
            policy_obj = CapabilityPolicy.objects.for_tenant(self.tenant).filter(agent_role=agent_role).first()
            if policy_obj:
                # If policy exists but lacks allowed_tools, fall back to sensible defaults per role
                allowed_tools = policy_obj.allowed_tools or []
                if not allowed_tools:
                    if agent_role == "public_assistant":
                        allowed_tools = [
                            "calendar.freeBusy.read",
                            "calendar.events.insert:public_bookings",
                            "email.send:confirmation_only",
                        ]
                    else:
                        allowed_tools = [
                            "calendar.freeBusy.read",
                            "calendar.events.read",
                            "calendar.events.insert:primary",
                            "email.send:any",
                            "reporting.notify:any",
                        ]
                capability_policy_data = {
                    "agent_role": policy_obj.agent_role,
                    "allowed_tools": allowed_tools,
                    "redaction_rules": policy_obj.redaction_rules or {},
                    "context_max_tokens": policy_obj.context_max_tokens,
                    "llm_temperature_override": policy_obj.llm_temperature_override,
                }
            else:
                # Fallback defaults if no policy exists yet
                if agent_role == "public_assistant":
                    capability_policy_data = {
                        "agent_role": agent_role,
                        "allowed_tools": ["calendar.freeBusy.read", "calendar.events.insert:public_bookings", "email.send:confirmation_only"],
                        "redaction_rules": {"strip_internal_emails": True},
                        "context_max_tokens": 1536,
                        "llm_temperature_override": None,
                    }
                else:
                    capability_policy_data = {
                        "agent_role": agent_role,
                        "allowed_tools": ["calendar.freeBusy.read", "calendar.events.read", "calendar.events.insert:primary", "email.send:any", "reporting.notify:any"],
                        "redaction_rules": {},
                        "context_max_tokens": 4096,
                        "llm_temperature_override": None,
                    }
        except Exception as e:
            logger.warning(f"[{request_id}] Could not load CapabilityPolicy: {e}")

        # Ensure minimal capabilities for non-boss roles regardless of stored policy
        if capability_policy_data.get("agent_role") and capability_policy_data.get("agent_role") != "boss_assistant":
            required_min = {
                "calendar.freeBusy.read",
                "calendar.events.insert:public_bookings",
                "email.send:confirmation_only",
            }
            current = set(capability_policy_data.get("allowed_tools", []))
            capability_policy_data["allowed_tools"] = list(current.union(required_min))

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
        }

        logger.info(f"[{request_id}] Starting orchestration for tenant {self.tenant.id}")

        try:
            # Run the graph
            final_state = self.graph.invoke(initial_state)
            
            # If channel is chat, generate a final response to inform the user
            chat_response = None
            if channel == "chat":
                chat_response = self._generate_final_chat_response(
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
                "chat_response": chat_response,  # Final response to user
            }

        except Exception as e:
            logger.error(f"[{request_id}] Orchestration failed: {e}", exc_info=True)
            return {
                "success": False,
                "request_id": request_id,
                "status": "failed",
                "error": str(e),
            }

