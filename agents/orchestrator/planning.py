"""
Planning logic for orchestrator.

Handles LLM-based planning and intent analysis.
"""
import json
import logging
import re
from typing import Dict

from llm.factory import LLMProviderFactory

logger = logging.getLogger(__name__)


class Planner:
    """
    Handles planning phase of orchestration.
    
    Uses LLM to analyze input and create execution plan.
    """
    
    def __init__(self, tenant):
        """
        Initialize planner.
        
        Args:
            tenant: Tenant instance
        """
        self.tenant = tenant
    
    def create_plan(self, state: Dict) -> Dict:
        """
        Create execution plan from state.
        
        Args:
            state: Orchestrator state
        
        Returns:
            Plan dictionary with agents and actions
        """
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
            plan = self._parse_plan(response.content, state)
            
            logger.info(f"[{state.get('request_id')}] Planning complete: {plan}")
            return plan
            
        except Exception as e:
            logger.error(f"[{state.get('request_id')}] Planning failed: {e}", exc_info=True)
            # Return fallback plan
            return self._create_fallback_plan(state)
    
    def _create_planning_prompt(self, state: Dict) -> str:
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
    
    def _get_system_prompt(self) -> str:
        """Get system prompt for planning LLM."""
        return """You are an intelligent orchestrator for an AI executive assistant.
Your role is to analyze user requests and determine which specialized agents to invoke.
Always respond with valid JSON. Be concise and efficient."""
    
    def _parse_plan(self, llm_response: str, state: Dict) -> Dict:
        """
        Parse LLM response into structured plan.
        
        Args:
            llm_response: Raw LLM response
            state: Current state
        
        Returns:
            Structured plan dictionary
        """
        # Try to extract JSON from response
        json_match = re.search(r'\{.*\}', llm_response, re.DOTALL)
        if json_match:
            try:
                plan = json.loads(json_match.group())
                return plan
            except json.JSONDecodeError as e:
                logger.warning(f"Failed to parse LLM JSON response: {e}")
        
        # Fallback: create basic plan based on input
        return self._create_fallback_plan(state)
    
    def _create_fallback_plan(self, state: Dict) -> Dict:
        """
        Create fallback plan using rule-based logic.
        
        Args:
            state: Current state
        
        Returns:
            Fallback plan dictionary
        """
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

