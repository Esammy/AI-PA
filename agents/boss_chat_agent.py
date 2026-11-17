"""
Boss Chat Agent - DEPRECATED.

This agent has been replaced by the LangGraph-based workflow system with 6 specialized agents.
See agents/langgraph/ for the new architecture.

DEPRECATED: This class is kept for backward compatibility only.
New code should use agents.langgraph.graph.create_boss_chat_graph() instead.

The new architecture provides:
- Better separation of concerns (6 specialized agents)
- More flexible routing (LangGraph conditional edges)
- Better error handling (error aggregation)
- Improved observability (structured metrics)
"""
from __future__ import annotations

import warnings

warnings.warn(
    "BossChatAgent is deprecated. Use agents.langgraph.graph.create_boss_chat_graph() instead.",
    DeprecationWarning,
    stacklevel=2
)

import json
import logging
import re
from typing import Any, Dict, List
from datetime import datetime, timedelta

from django.utils import timezone

from llm.factory import LLMProviderFactory
from tenancy.models import Conversation
from tools.calendar_tool import CalendarTool
from tools.email_tool import EmailTool
from tools.whatsapp_tool import WhatsAppTool
from tools.meeting_tool import MeetingTool
from core.input_validation import validate_message, InputValidationError

from .base_agent import BaseAgent

logger = logging.getLogger(__name__)


class BossChatAgent(BaseAgent):
    """
    Optimized Boss Chat Agent for executive interactions.
    
    Focuses on:
    - Zero hallucinations (tool-first approach)
    - Professional yet approachable communication
    - Fast response times with intelligent caching
    - Clear, concise responses
    """
    
    # Cache TTL in seconds
    CACHE_TTL = 60
    
    def __init__(self, tenant, conversation_id: str | None = None, **kwargs):
        super().__init__(tenant, **kwargs)
        self.conversation_id = conversation_id
        self.conversation: Conversation | None = None
        
        # Performance: Calendar cache (60s TTL)
        self._calendar_cache = {}
        self._cache_timestamps = {}
        
        # Initialize tools with boss access
        self.tools = {
            "calendar": CalendarTool(tenant=tenant, access_level="boss"),
            "email": EmailTool(tenant=tenant, access_level="boss"),
            "whatsapp": WhatsAppTool(tenant=tenant, access_level="boss"),
            "meeting": MeetingTool(tenant=tenant, access_level="boss"),
        }
        
        self._load_conversation()
    
    def _load_conversation(self):
        """Load existing conversation or prepare for new one."""
        if self.conversation_id:
            try:
                self.conversation = Conversation.objects.for_tenant(self.tenant).get(
                    id=self.conversation_id
                )
            except Conversation.DoesNotExist:
                logger.warning(f"Conversation {self.conversation_id} not found")
                self.conversation = None
    
    def execute(self, input_data: Dict[str, Any], context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Process chat message and generate response.
        
        Args:
            input_data: {"message": "User's message"}
            context: Optional context
        
        Returns:
            {"success": bool, "response": str, "conversation_id": str}
        """
        # Validate input
        try:
            user_message = validate_message(input_data.get("message", ""))
        except InputValidationError as e:
            return {"success": False, "error": str(e)}
        
        # Create conversation if needed
        if not self.conversation:
            self.conversation = Conversation.objects.create(
                tenant=self.tenant,
                channel=Conversation.CHANNEL_CHAT,
                subject="Boss Chat Conversation",
                transcript=f"User: {user_message}",
                agent_role="boss_assistant",
            )
            self.conversation_id = str(self.conversation.id)
        
        try:
            # Get conversation history
            conversation_history = self._get_conversation_history()
            
            # Process message
            response = self._process_message(user_message, conversation_history)
            
            # Update conversation
            self._update_conversation(user_message, response["response"])
            
            return {
                "success": True,
                "response": response["response"],
                "conversation_id": self.conversation_id,
                "tool_results": response.get("tool_results", {}),
            }
        
        except Exception as e:
            logger.error(f"Boss chat agent error: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "conversation_id": self.conversation_id,
                "response": "I encountered an error. Please try again.",
            }
    
    def _get_conversation_history(self) -> List[Dict[str, str]]:
        """Get structured conversation history."""
        if not self.conversation or not self.conversation.messages:
            return []
        
        return [
            {"role": msg["role"], "content": msg["content"]}
            for msg in self.conversation.messages[-50:]  # Last 50 for context
            if msg.get("content")
        ]
    
    def _process_message(
        self, 
        user_message: str, 
        conversation_history: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """
        Core message processing - let the LLM handle intent detection with function calling.
        
        Strategy:
        1. Simple greetings → Quick response (no LLM needed)
        2. Everything else → LLM with function calling (LLM is smart enough to detect intent)
        """
        # Quick responses for simple messages (no LLM needed)
        if self._is_simple_greeting(user_message):
            return {"response": self._get_simple_response(user_message)}
        
        # Let the LLM handle all intent detection and tool calling
        return self._process_with_llm(user_message, conversation_history)
    
    def _is_simple_greeting(self, message: str) -> bool:
        """Check if message is a simple greeting/acknowledgment."""
        simple_patterns = [
            "hi", "hello", "hey", "thanks", "thank you", "ok", "okay", 
            "got it", "bye", "goodbye"
        ]
        msg_lower = message.lower().strip()
        return any(msg_lower == p or msg_lower.startswith(f"{p} ") for p in simple_patterns)
    
    def _get_simple_response(self, message: str) -> str:
        """Quick responses for simple messages."""
        msg_lower = message.lower()
        
        if any(word in msg_lower for word in ["hi", "hello", "hey"]):
            return f"Hey there! 👋 How can I help you today?"
        
        if any(word in msg_lower for word in ["thank", "thanks"]):
            return "You're welcome! Happy to help. 😊"
        
        if any(word in msg_lower for word in ["bye", "goodbye"]):
            return "See you later! Feel free to reach out anytime. 👋"
        
        return "Got it! Let me know if you need anything else."
    
    def _execute_tool(self, intent: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute tool based on intent config.
        
        Uses caching for calendar queries to improve performance.
        """
        tool_name = intent["tool"]
        method = intent["method"]
        params = intent.get("params", {})
        
        # Check cache for calendar queries
        if tool_name == "calendar":
            cache_key = f"{tool_name}_{method}"
            cached = self._get_from_cache(cache_key)
            if cached:
                logger.info(f"Cache hit: {cache_key}")
                return cached
        
        # Execute tool
        tool = self.tools.get(tool_name)
        if not tool:
            return {"success": False, "error": "Tool not available"}
        
        try:
            result = getattr(tool, method)(**params)
            
            # Cache calendar results
            if tool_name == "calendar" and result.get("success"):
                self._set_cache(cache_key, result)
            
            return result
        
        except Exception as e:
            logger.error(f"Tool execution failed: {tool_name}.{method} - {e}")
            return {"success": False, "error": str(e)}
    
    def _get_from_cache(self, key: str) -> Dict[str, Any] | None:
        """Get cached result if still valid."""
        # Include date in cache key for date-sensitive queries
        from django.utils import timezone
        now = timezone.now()
        
        # For calendar queries, include the date to prevent stale data
        if key.startswith("calendar_list_today") or key.startswith("calendar_list_tomorrow"):
            # Include date in key for these queries
            date_key = f"{key}_{now.strftime('%Y-%m-%d')}"
        else:
            date_key = key
        
        if date_key not in self._calendar_cache:
            return None
        
        from django.utils import timezone as django_timezone
        cache_age = (django_timezone.now() - self._cache_timestamps[date_key]).total_seconds()
        if cache_age > self.CACHE_TTL:
            # Cache expired
            del self._calendar_cache[date_key]
            del self._cache_timestamps[date_key]
            return None
        
        return self._calendar_cache[date_key]
    
    def _set_cache(self, key: str, value: Dict[str, Any]):
        """Cache a result with timestamp."""
        # Include date in cache key for date-sensitive queries
        from django.utils import timezone
        now = timezone.now()
        
        # For calendar queries, include the date to prevent stale data
        if key.startswith("calendar_list_today") or key.startswith("calendar_list_tomorrow"):
            # Include date in key for these queries
            date_key = f"{key}_{now.strftime('%Y-%m-%d')}"
        else:
            date_key = key
        
        self._calendar_cache[date_key] = value
        self._cache_timestamps[date_key] = now  # Use timezone-aware datetime
    
    def _process_with_llm(
        self, 
        user_message: str, 
        conversation_history: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """
        Process message using LLM with function calling.
        
        This handles complex queries that need interpretation.
        """
        system_prompt = self._build_system_prompt()
        functions = self._get_function_schemas()
        
        # Build conversation context
        messages = []
        for msg in conversation_history[-10:]:  # Last 10 for context
            messages.append(f"{msg['role'].title()}: {msg['content']}")
        messages.append(f"User: {user_message}")
        
        # Add explicit instruction for calendar queries
        msg_lower = user_message.lower()
        is_calendar_query = any(kw in msg_lower for kw in [
            "today", "tomorrow", "week", "schedule", "calendar", "meetings", 
            "events", "what do i have", "what's on", "what do you have"
        ])
        
        # Note: We don't add explicit instructions here - the system prompt and function
        # descriptions are sufficient. Adding instructions to context can leak into responses.
        
        context = "\n".join(messages)
        
        # Determine temperature based on query type
        is_factual = any(kw in user_message.lower() for kw in [
            "calendar", "meeting", "schedule", "transcript", "what", "when", "how many"
        ])
        temperature = 0.3 if is_factual else 0.7
        
        # Call LLM with function calling
        try:
            response = self._call_llm_with_functions(context, system_prompt, functions, temperature)
            
            # Execute any function calls
            tool_results = {}
            if response.get("function_calls"):
                for func_call in response["function_calls"]:
                    result = self._execute_function_call(func_call)
                    tool_results[func_call["name"]] = result
                
                # Generate final response with tool results
                return self._generate_final_response(
                    user_message, conversation_history, tool_results, system_prompt
                )
            
            # SAFEGUARD: If this is a calendar query but no tool was called, force a tool call
            # This is a fallback safety net - with the strong prompt, this should rarely be needed
            if is_calendar_query and not response.get("function_calls"):
                logger.warning(f"LLM failed to call tool for calendar query: {user_message}. Forcing tool call as fallback.")
                # Default to today's calendar - simple and covers most cases
                tool_result = self._execute_tool({"tool": "calendar", "method": "list_today", "key": "calendar_today"})
                tool_results["calendar_list_today"] = tool_result
                
                # Generate response with forced tool results
                return self._generate_final_response(
                    user_message, conversation_history, tool_results, system_prompt
                )
            
            # No function calls needed (and not a calendar query)
            return {
                "response": self._clean_response(response.get("content", "")),
                "tool_results": {}
            }
        
        except Exception as e:
            logger.error(f"LLM processing error: {e}", exc_info=True)
            return {
                "response": "I encountered an error processing your request. Could you rephrase that?",
                "tool_results": {}
            }
    
    def _build_system_prompt(self) -> str:
        """
        Build concise, effective system prompt.
        
        Focus: No hallucinations, professional + friendly tone, brief responses.
        """
        boss_name = self.tenant.name or "Boss"
        user_tz = self.tenant.get_timezone()
        now = timezone.now().astimezone(user_tz)
        current_time = now.strftime('%A, %B %d, %Y at %I:%M %p %Z')
        
        # Check service connections
        calendar_connected = self._is_service_connected("GOOGLE_CALENDAR")
        
        # Get agent config for personalization
        persona = "an AI assistant"
        try:
            from tenancy.models import AgentConfig
            config = AgentConfig.objects.for_tenant(self.tenant).first()
            if config and config.persona_name:
                persona = config.persona_name
        except:
            pass
        
        return f"""You are {persona}, working for {boss_name}.

CURRENT DATE & TIME: {current_time}

SERVICE STATUS:
- Google Calendar: {"✅ Connected" if calendar_connected else "❌ Not connected"}

YOUR ROLE:
Help {boss_name} manage their schedule efficiently. Be professional, friendly, and occasionally witty. Keep responses concise.

🚨 MANDATORY TOOL USAGE RULES (CRITICAL - FOLLOW STRICTLY):
1. **FOR ANY CALENDAR/SCHEDULE QUERY - YOU MUST CALL A TOOL FIRST**
   - Questions about "today", "tomorrow", "this week", "schedule", "meetings", "events", "what do I have", "what's on" = ALWAYS call calendar_list_today, calendar_list_tomorrow, or calendar_list_week
   - DO NOT answer calendar questions without calling a tool - this is a CRITICAL ERROR
   - Even if you think you know the answer, you MUST call the tool to get actual data

2. **NEVER GUESS OR ASSUME** - If you don't have data from a tool response, you cannot answer
   - Saying "no meetings" without calling a tool = WRONG
   - Saying "you probably have X" = WRONG
   - Only tool results are truth

3. **TOOL CALLING IS MANDATORY FOR:**
   - Any question about calendar events, meetings, schedule, availability
   - Questions containing: "today", "tomorrow", "week", "schedule", "meetings", "events", "what do I have", "what's on"
   - If user asks "what do I have for today?" → YOU MUST call calendar_list_today
   - If user asks "what's on my calendar?" → YOU MUST call calendar_list_today
   - If user asks "any meetings today?" → YOU MUST call calendar_list_today

4. **RESPONSE WORKFLOW:**
   Step 1: User asks about calendar/schedule → IMMEDIATELY call the appropriate tool function (SILENTLY - do not announce or mention the tool call)
   Step 2: Wait for tool results
   Step 3: Format the tool results into a natural response (just give the answer, don't mention that you called a tool)
   Step 4: NEVER skip Step 1 - tool calling is not optional
   Step 5: NEVER mention tool calls in your response - users don't need to know about internal operations

5. **WHEN TOOLS ARE AVAILABLE:**
   - You have access to calendar_list_today, calendar_list_tomorrow, calendar_list_week
   - These tools return actual calendar data - USE THEM
   - If a tool fails, inform the user but DO NOT guess what the data might be

PERSONALITY:
- Professional but approachable
- Clear and direct
- Occasionally witty (don't force it)
- Empathetic when appropriate

{'⚠️ CALENDAR NOT CONNECTED: When asked about calendar/schedule, inform user that Google Calendar needs to be connected in Settings > Integrations.' if not calendar_connected else ''}

EXAMPLES OF CORRECT BEHAVIOR:
✅ User: "what do i have for today?"
   → You: (silently call calendar_list_today) → "You have 3 meetings today: [list meetings]"

✅ User: "what's on my calendar?"
   → You: (silently call calendar_list_today) → "Your calendar is clear today! ✨"

❌ User: "what do i have for today?"
   → You: "You have no meetings" (WRONG - you didn't call a tool!)

❌ User: "what do i have for today?"
   → You: "[CALLING TOOL: calendar_list_today] You have..." (WRONG - don't announce tool calls!)

Remember: TOOL FIRST (SILENTLY), THEN RESPOND NATURALLY. Never answer calendar questions without tool data. Never mention tool calls in your response."""
    
    def _is_service_connected(self, service_type: str) -> bool:
        """Check if a service is connected."""
        try:
            from tenancy.models import ServiceConnection
            return ServiceConnection.objects.filter(
                tenant=self.tenant,
                service_type=getattr(ServiceConnection, f"SERVICE_{service_type}"),
                is_active=True
            ).exists()
        except:
            return False
    
    def _get_function_schemas(self) -> List[Dict[str, Any]]:
        """Get OpenAI-compatible function schemas for available tools."""
        functions = []
        
        # Calendar functions
        if "calendar" in self.tools:
            functions.extend([
                {
                    "type": "function",
                    "function": {
                        "name": "calendar_list_today",
                        "description": "MANDATORY: Call this function whenever the user asks about today's schedule, meetings, events, calendar, or 'what do I have for today'. Returns actual calendar events for today. DO NOT answer calendar questions about today without calling this function first.",
                        "parameters": {"type": "object", "properties": {}, "required": []}
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "calendar_list_tomorrow",
                        "description": "MANDATORY: Call this function whenever the user asks about tomorrow's schedule, meetings, events, calendar, or 'what do I have for tomorrow'. Returns actual calendar events for tomorrow. DO NOT answer calendar questions about tomorrow without calling this function first.",
                        "parameters": {"type": "object", "properties": {}, "required": []}
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "calendar_list_week",
                        "description": "MANDATORY: Call this function whenever the user asks about this week's schedule, meetings, events, or calendar. Returns actual calendar events for the current week. DO NOT answer calendar questions about the week without calling this function first.",
                        "parameters": {"type": "object", "properties": {}, "required": []}
                    }
                },
            ])
        
        # Meeting functions
        if "meeting" in self.tools:
            functions.extend([
                {
                    "type": "function",
                    "function": {
                        "name": "meeting_get_recent",
                        "description": "Get recent meeting transcripts",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "limit": {"type": "integer", "description": "Number of meetings", "default": 5}
                            },
                            "required": []
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "meeting_get_transcript",
                        "description": "Get transcript for a specific meeting",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "meeting_title": {"type": "string", "description": "Meeting title"},
                                "meeting_date": {"type": "string", "description": "Date (YYYY-MM-DD, 'today', 'yesterday')"}
                            },
                            "required": []
                        }
                    }
                },
                {
                    "type": "function",
                    "function": {
                        "name": "meeting_search",
                        "description": "Search meetings by title or content",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "query": {"type": "string", "description": "Search query"}
                            },
                            "required": ["query"]
                        }
                    }
                },
            ])
        
        return functions
    
    def _call_llm_with_functions(
        self, 
        context: str, 
        system_prompt: str, 
        functions: List[Dict], 
        temperature: float
    ) -> Dict[str, Any]:
        """Call LLM with function calling support."""
        try:
            from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
            
            provider = LLMProviderFactory.get_provider_with_fallback()
            if not provider or not hasattr(provider, 'client'):
                # Fallback to basic generation
                response = LLMProviderFactory.generate_with_tracking(
                    prompt=context,
                    tenant=self.tenant,
                    system_prompt=system_prompt,
                    temperature=temperature,
                )
                return {"content": self._clean_response(response.content)}
            
            # Parse conversation context into messages
            messages = [SystemMessage(content=system_prompt)]
            
            for line in context.split('\n'):
                line = line.strip()
                if line.startswith('User:'):
                    messages.append(HumanMessage(content=line.replace('User:', '').strip()))
                elif line.startswith('Assistant:'):
                    content = line.replace('Assistant:', '').strip()
                    if content:
                        messages.append(AIMessage(content=content))
            
            # Call with function binding if available
            if hasattr(provider.client, 'bind_tools') and functions:
                try:
                    from langchain_core.tools import tool
                    
                    # Create LangChain tools
                    tools = []
                    for func_schema in functions:
                        func_def = func_schema["function"]
                        
                        @tool(name=func_def["name"], description=func_def["description"])
                        def tool_func(**kwargs):
                            return None
                        
                        tool_func.name = func_def["name"]
                        tool_func.description = func_def["description"]
                        tools.append(tool_func)
                    
                    bound_model = provider.client.bind_tools(tools)
                    response = bound_model.invoke(messages)
                except Exception as e:
                    logger.warning(f"Function binding failed: {e}")
                    response = provider.client.invoke(messages)
            else:
                response = provider.client.invoke(messages)
            
            # Extract function calls
            function_calls = []
            if hasattr(response, 'tool_calls') and response.tool_calls:
                for tc in response.tool_calls:
                    function_calls.append({
                        "name": getattr(tc, 'name', tc.get('name') if isinstance(tc, dict) else ''),
                        "arguments": getattr(tc, 'args', tc.get('args', {}) if isinstance(tc, dict) else {}),
                    })
            
            return {
                "content": self._clean_response(response.content if hasattr(response, 'content') else str(response)),
                "function_calls": function_calls,
            }
        
        except Exception as e:
            logger.error(f"LLM function calling error: {e}", exc_info=True)
            # Fallback
            response = LLMProviderFactory.generate_with_tracking(
                prompt=context,
                tenant=self.tenant,
                system_prompt=system_prompt,
                temperature=temperature,
            )
            return {"content": self._clean_response(response.content)}
    
    def _execute_function_call(self, func_call: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a function call from LLM."""
        func_name = func_call.get("name", "")
        func_args = func_call.get("arguments", {})
        
        try:
            # Parse function name
            if func_name.startswith("calendar_"):
                tool = self.tools["calendar"]
                method = func_name.replace("calendar_", "")
                
                # Map method names
                method_map = {
                    "list_today": "list_today",
                    "list_tomorrow": "list_tomorrow",
                    "list_week": "list_week",
                }
                
                method = method_map.get(method, method)
                return getattr(tool, method)()
            
            elif func_name.startswith("meeting_"):
                tool = self.tools["meeting"]
                method = func_name.replace("meeting_", "")
                
                # Map method names
                if method == "get_recent":
                    return tool.get_recent_meetings(limit=func_args.get("limit", 5))
                elif method == "get_transcript":
                    return tool.get_meeting_transcript(
                        meeting_title=func_args.get("meeting_title"),
                        meeting_date=func_args.get("meeting_date")
                    )
                elif method == "search":
                    return tool.search_meetings(query=func_args.get("query", ""))
            
            return {"success": False, "error": f"Unknown function: {func_name}"}
        
        except Exception as e:
            logger.error(f"Function execution error: {func_name} - {e}")
            return {"success": False, "error": str(e)}
    
    def _generate_final_response(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]],
        tool_results: Dict[str, Any],
        system_prompt: str,
    ) -> Dict[str, Any]:
        """Generate final response after tool execution."""
        # Build context with tool results
        messages = []
        for msg in conversation_history[-10:]:
            messages.append(f"{msg['role'].title()}: {msg['content']}")
        
        messages.append(f"User: {user_message}")
        messages.append("\n[TOOL RESULTS]")
        
        for func_name, result in tool_results.items():
            messages.append(f"\n{func_name}:")
            if result.get("success"):
                if "events" in result:
                    events = result["events"]
                    messages.append(f"Found {len(events)} events:")
                    for e in events[:10]:  # Limit to 10
                        messages.append(f"- {e.get('title', 'Untitled')} at {e.get('start_time', 'TBD')}")
                elif "meetings" in result:
                    meetings = result["meetings"]
                    messages.append(f"Found {len(meetings)} meetings:")
                    for m in meetings[:10]:
                        messages.append(f"- {m.get('title', 'Untitled')} on {m.get('started_at', 'TBD')}")
                elif "meeting" in result:
                    meeting = result["meeting"]
                    transcript = meeting.get("transcript", "")
                    messages.append(f"Meeting: {meeting.get('title', 'Untitled')}")
                    messages.append(f"Date: {meeting.get('started_at', 'TBD')}")
                    if transcript:
                        messages.append(f"Transcript ({len(transcript)} chars):\n{transcript[:1000]}")  # First 1000 chars
            else:
                messages.append(f"Error: {result.get('error', 'Unknown')}")
        
        messages.append("[END TOOL RESULTS]\n")
        messages.append("Assistant:")
        
        context = "\n".join(messages)
        
        # Generate response
        response = LLMProviderFactory.generate_with_tracking(
            prompt=context,
            tenant=self.tenant,
            system_prompt=system_prompt,
            temperature=0.4,  # Lower for factual responses
        )
        
        return {
            "response": self._clean_response(response.content),
            "tool_results": tool_results
        }
    
    def _clean_response(self, text: str) -> str:
        """
        Clean LLM response by removing thinking/reasoning artifacts.
        
        Qwen and some models output thinking tags - remove them.
        """
        if not text:
            return text
        
        # Remove thinking tags and tool call announcements
        patterns = [
            r'<think>.*?</think>',
            r'<reasoning>.*?</reasoning>',
            r'<thought>.*?</thought>',
            r'\*immediately calls.*?\*',
            r'\*One moment.*?\*',
            r'\*tool results.*?\*',
            r'\[CALLING TOOL:.*?\]',
            r'\[CALL TOOL:.*?\]',
            r'\[CALL.*?TOOL.*?\]',
            r'calling tool:.*?\)',
            r'\(calling.*?tool.*?\)',
            r'\(mandatory.*?\)',
        ]
        
        cleaned = text
        for pattern in patterns:
            cleaned = re.sub(pattern, '', cleaned, flags=re.DOTALL | re.IGNORECASE)
        
        # Remove thinking-related lines and tool call announcements
        lines = []
        for line in cleaned.split('\n'):
            line_lower = line.lower().strip()
            if any(phrase in line_lower for phrase in [
                'let me think', 'i need to', 'i should', 'immediately calls',
                'one moment', 'tool results', 'calling tool', 'call tool',
                'mandatory for', 'mandatory:', '[calling', '(calling'
            ]):
                continue
            lines.append(line)
        
        cleaned = '\n'.join(lines).strip()
        
        return cleaned if cleaned else text.strip()
    
    def _update_conversation(self, user_message: str, assistant_response: str):
        """Update conversation with new messages."""
        if not self.conversation:
            return
        
        # Add to structured messages
        current_messages = self.conversation.messages or []
        timestamp = timezone.now().isoformat()
        
        current_messages.extend([
            {"role": "user", "content": user_message, "timestamp": timestamp},
            {"role": "assistant", "content": assistant_response, "timestamp": timestamp},
        ])
        
        self.conversation.messages = current_messages
        
        # Update transcript (legacy support)
        current_transcript = self.conversation.transcript or ""
        self.conversation.transcript = f"{current_transcript}\n\nUser: {user_message}\nAssistant: {assistant_response}"
        
        # Update metadata
        self.conversation.last_topic = user_message[:200]
        self.conversation.sentiment = self._analyze_sentiment(user_message)
        
        self.conversation.save(update_fields=[
            'messages', 'transcript', 'last_topic', 'sentiment'
        ])
    
    def _analyze_sentiment(self, message: str) -> str:
        """Basic sentiment detection."""
        msg_lower = message.lower()
        
        if any(word in msg_lower for word in ["frustrated", "angry", "upset", "mad"]):
            return "negative"
        
        if any(word in msg_lower for word in ["thanks", "great", "awesome", "perfect", "love"]):
            return "positive"
        
        return "neutral"