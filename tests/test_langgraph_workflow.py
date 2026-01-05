"""
Integration tests for LangGraph Boss Chat workflow.

Tests the full workflow from user message to final response,
including all 6 specialized agents and conditional routing.
"""
from __future__ import annotations

import json
from unittest.mock import Mock, patch, MagicMock
from django.test import TestCase
from django.utils import timezone

from agents.langgraph.graph import create_boss_chat_graph
from agents.langgraph.state import initialize_state, BossChatState
from tenancy.models import Tenant, Conversation


class MockResponse:
    """Simple mock response object for LLM mocks."""
    def __init__(self, content):
        self.content = content


class LangGraphWorkflowTestCase(TestCase):
    """Integration tests for LangGraph workflow."""
    
    def setUp(self):
        """Set up test tenant and fixtures."""
        self.tenant = Tenant.objects.create(
            external_id="test-tenant-langgraph",
            name="LangGraph Test Tenant",
            slug="langgraph-test",
        )
        
        # Create a test conversation
        self.conversation = Conversation.objects.create(
            tenant=self.tenant,
            channel=Conversation.CHANNEL_CHAT,
            subject="Test Conversation",
            transcript="User: Hello\nAssistant: Hi there!",
            agent_role="boss_assistant",
            messages=[
                {"role": "user", "content": "Hello", "timestamp": timezone.now().isoformat()},
                {"role": "assistant", "content": "Hi there!", "timestamp": timezone.now().isoformat()},
            ],
        )
    
    def test_initialize_state_with_conversation(self):
        """Test state initialization with conversation history."""
        state = initialize_state(
            user_message="What meetings do I have today?",
            conversation_id=str(self.conversation.id),
            tenant=self.tenant,
        )
        
        self.assertEqual(state["user_message"], "What meetings do I have today?")
        self.assertEqual(state["conversation_id"], str(self.conversation.id))
        self.assertIsInstance(state["conversation_history"], list)
        self.assertGreater(len(state["conversation_history"]), 0)
        self.assertIn("agent_outputs", state)
        self.assertIn("metadata", state)
    
    def test_initialize_state_without_conversation(self):
        """Test state initialization without conversation."""
        state = initialize_state(
            user_message="Hello",
            conversation_id=None,
            tenant=self.tenant,
        )
        
        self.assertEqual(state["user_message"], "Hello")
        self.assertIsNone(state["conversation_id"])
        self.assertEqual(state["conversation_history"], [])
        self.assertIn("agent_outputs", state)
    
    @patch('agents.langgraph.orchestrator_agent.LLMProviderFactory.generate_with_tracking')
    def test_orchestrator_intent_classification(self, mock_llm):
        """Test orchestrator agent intent classification."""
        # Mock LLM response for intent classification
        mock_response = Mock()
        mock_response.content = json.dumps({
            "intent": "calendar_query",
            "next_agents": ["calendar_meeting_agent"],
            "confidence": 0.9,
            "reasoning": "User is asking about calendar"
        })
        mock_llm.return_value = mock_response
        
        from agents.langgraph.orchestrator_agent import OrchestratorAgent
        
        agent = OrchestratorAgent(self.tenant)
        state = initialize_state("What meetings do I have today?", tenant=self.tenant)
        
        result_state = agent.run(state)
        
        self.assertEqual(result_state["intent"], "calendar_query")
        self.assertIn("calendar_meeting_agent", result_state["next_agents"])
        mock_llm.assert_called_once()
    
    @patch('tools.calendar_tool.CalendarTool')
    def test_calendar_meeting_agent_list_operation(self, mock_calendar_tool_class):
        """Test calendar meeting agent list operation."""
        # Mock calendar tool
        mock_calendar_tool = Mock()
        mock_calendar_tool.list_today.return_value = {
            "success": True,
            "events": [
                {"id": "1", "title": "Meeting 1", "start_time": "2024-01-15 10:00 AM"},
                {"id": "2", "title": "Meeting 2", "start_time": "2024-01-15 2:00 PM"},
            ],
            "count": 2,
        }
        mock_calendar_tool_class.return_value = mock_calendar_tool
        
        from agents.langgraph.calendar_meeting_agent import CalendarMeetingAgent
        
        agent = CalendarMeetingAgent(self.tenant)
        state = initialize_state("What meetings do I have today?", tenant=self.tenant)
        state["intent"] = "calendar_query"
        
        result_state = agent.run(state)
        
        calendar_output = result_state["agent_outputs"]["calendar_meeting"]
        self.assertEqual(calendar_output["action"], "list")
        self.assertEqual(calendar_output["status"], "success")
        self.assertEqual(calendar_output["count"], 2)
        mock_calendar_tool.list_today.assert_called_once()
    
    @patch('tools.meeting_tool.MeetingTool')
    @patch('agents.langgraph.meeting_minutes_agent.LLMProviderFactory.generate_with_tracking')
    def test_meeting_minutes_agent_transcript_retrieval(self, mock_llm, mock_meeting_tool_class):
        """Test meeting minutes agent transcript retrieval."""
        # Mock meeting tool
        mock_meeting_tool = Mock()
        mock_meeting_tool.get_meeting_transcript.return_value = {
            "success": True,
            "meeting": {
                "id": "meeting-123",
                "transcript": "Meeting transcript content here...",
            },
        }
        mock_meeting_tool_class.return_value = mock_meeting_tool
        
        # Mock LLM for structured extraction
        mock_response = Mock()
        mock_response.content = json.dumps({
            "action_items": ["Task 1", "Task 2"],
            "decisions": ["Decision 1"],
            "attendees": ["John", "Jane"],
            "key_points": ["Point 1"],
            "summary": "Meeting summary"
        })
        mock_llm.return_value = mock_response
        
        from agents.langgraph.meeting_minutes_agent import MeetingMinutesAgent
        
        agent = MeetingMinutesAgent(self.tenant)
        state = initialize_state("Show me the transcript from yesterday's meeting", tenant=self.tenant)
        state["intent"] = "meeting_transcript"
        
        result_state = agent.run(state)
        
        minutes_output = result_state["agent_outputs"]["meeting_minutes"]
        self.assertEqual(minutes_output["status"], "success")
        self.assertIn("extracted_data", minutes_output)
        extracted = minutes_output["extracted_data"]
        self.assertIn("action_items", extracted)
        self.assertIn("summary", extracted)
    
    @patch('tools.email_tool.EmailTool')
    def test_message_agent_invitation_sending(self, mock_email_tool_class):
        """Test message agent sending invitations."""
        # Mock email tool
        mock_email_tool = Mock()
        mock_email_tool.send_confirmation.return_value = {
            "success": True,
            "message_id": "msg-123",
        }
        mock_email_tool_class.return_value = mock_email_tool
        
        from agents.langgraph.message_agent import MessageAgent
        
        agent = MessageAgent(self.tenant)
        state = initialize_state("Book a meeting", tenant=self.tenant)
        
        # Simulate successful booking that needs invitation
        state["agent_outputs"]["calendar_meeting"] = {
            "action": "book_event",
            "status": "success",
            "success": True,
            "needs_invitation": True,
            "attendee_emails": ["test@example.com"],
            "title": "Test Meeting",
            "start_time": "Tomorrow at 2pm",
        }
        
        result_state = agent.run(state)
        
        message_output = result_state["agent_outputs"]["message"]
        self.assertEqual(message_output["type"], "invitation")
        self.assertEqual(message_output["status"], "sent")
        mock_email_tool.send_confirmation.assert_called_once()
    
    @patch('agents.langgraph.general_agent.LLMProviderFactory.generate_with_tracking')
    def test_general_agent_greeting_handling(self, mock_llm):
        """Test general agent handling greetings."""
        # Mock LLM response
        mock_response = Mock()
        mock_response.content = "Hello! How can I help you today?"
        mock_llm.return_value = mock_response
        
        from agents.langgraph.general_agent import GeneralAgent
        
        agent = GeneralAgent(self.tenant)
        state = initialize_state("Hello", tenant=self.tenant)
        state["intent"] = "greeting"
        
        result_state = agent.run(state)
        
        general_output = result_state["agent_outputs"]["general"]
        self.assertEqual(general_output["status"], "handled")
        self.assertIn("response", general_output)
        mock_llm.assert_called_once()
    
    @patch('agents.langgraph.responder_agent.LLMProviderFactory.generate_with_tracking')
    def test_responder_agent_synthesis(self, mock_llm):
        """Test responder agent synthesizing final response."""
        # Mock LLM response
        mock_response = Mock()
        mock_response.content = "I found 2 meetings in your calendar today."
        mock_llm.return_value = mock_response
        
        from agents.langgraph.responder_agent import ResponderAgent
        
        agent = ResponderAgent(self.tenant)
        state = initialize_state("What meetings do I have today?", tenant=self.tenant)
        
        # Simulate agent outputs
        state["agent_outputs"]["calendar_meeting"] = {
            "action": "list",
            "status": "success",
            "count": 2,
            "events": [],
        }
        
        result_state = agent.run(state)
        
        self.assertIsNotNone(result_state["final_response"])
        self.assertIn("meetings", result_state["final_response"].lower())
        mock_llm.assert_called_once()
    
    @patch('agents.langgraph.responder_agent.LLMProviderFactory.generate_with_tracking')
    @patch('agents.langgraph.calendar_meeting_agent.LLMProviderFactory.generate_with_tracking')
    @patch('agents.langgraph.orchestrator_agent.LLMProviderFactory.generate_with_tracking')
    @patch('tools.email_tool.EmailTool')
    @patch('tools.calendar_tool.CalendarTool')
    def test_full_workflow_booking_with_invitation(
        self,
        mock_calendar_tool_class,
        mock_email_tool_class,
        mock_orchestrator_llm,
        mock_calendar_llm,
        mock_responder_llm,
    ):
        """Test full workflow: booking meeting with automatic invitation."""
        # Mock orchestrator LLM
        mock_orch_response = MockResponse(json.dumps({
            "intent": "book_meeting",
            "next_agents": ["calendar_meeting_agent"],
            "confidence": 0.9,
            "reasoning": "User wants to book a meeting"
        }))
        mock_orchestrator_llm.return_value = mock_orch_response
        
        # Mock calendar agent LLM for extracting booking data
        mock_calendar_extract_response = MockResponse(json.dumps({
            "contact_name": "John",
            "contact_email": "john@example.com",
            "meeting_purpose": "General discussion",
            "preferred_times": ["tomorrow at 2pm"],
            "duration_minutes": 30,
            "contact_phone": None,
            "additional_attendees": []
        }))
        mock_calendar_llm.return_value = mock_calendar_extract_response
        
        # Mock calendar tool (CalendarTool returns meeting_details dict)
        mock_calendar_tool = Mock()
        mock_calendar_tool.book_event.return_value = {
            "success": True,
            "meeting_details": {
                "event_id": "event-123",
                "google_event_id": "google-123",
                "title": "Meeting with John",
                "formatted_start_time": "Tomorrow at 2pm",
                "start_time": "2024-01-16T14:00:00Z",
                "end_time": "2024-01-16T14:30:00Z",
                "contact_name": "John",
                "contact_email": "john@example.com",
                "meet_link": "https://meet.google.com/abc-defg-hij",
            },
        }
        mock_calendar_tool_class.return_value = mock_calendar_tool
        
        # Mock email tool
        mock_email_tool = Mock()
        mock_email_tool.send_confirmation.return_value = {
            "success": True,
            "message_id": "msg-123",
        }
        mock_email_tool_class.return_value = mock_email_tool
        
        # Mock responder LLM
        mock_resp_response = MockResponse("I've booked the meeting for tomorrow at 2pm and sent an invitation to John.")
        mock_responder_llm.return_value = mock_resp_response
        
        # Create graph and run workflow
        graph = create_boss_chat_graph(self.tenant)
        state = initialize_state(
            "Book a meeting with John tomorrow at 2pm",
            tenant=self.tenant
        )
        
        final_state = graph.run(state)
        
        # Verify final response
        self.assertIsNotNone(final_state["final_response"])
        self.assertIn("booked", final_state["final_response"].lower())
        
        # Verify calendar operation
        calendar_output = final_state["agent_outputs"]["calendar_meeting"]
        self.assertEqual(calendar_output["action"], "book_event")
        self.assertEqual(calendar_output["status"], "success")
        
        # Verify invitation was sent
        message_output = final_state["agent_outputs"]["message"]
        self.assertEqual(message_output["type"], "invitation")
        self.assertEqual(message_output["status"], "sent")
        
        # Verify orchestrator classified intent
        self.assertEqual(final_state["intent"], "book_meeting")
    
    @patch('tools.calendar_tool.CalendarTool')
    @patch('agents.langgraph.orchestrator_agent.LLMProviderFactory.generate_with_tracking')
    @patch('agents.langgraph.responder_agent.LLMProviderFactory.generate_with_tracking')
    def test_full_workflow_calendar_query(
        self,
        mock_responder_llm,
        mock_orchestrator_llm,
        mock_calendar_tool_class,
    ):
        """Test full workflow: calendar query."""
        # Mock orchestrator LLM
        mock_orch_response = Mock()
        mock_orch_response.content = json.dumps({
            "intent": "calendar_query",
            "next_agents": ["calendar_meeting_agent"],
            "confidence": 0.9,
            "reasoning": "User is asking about calendar"
        })
        mock_orchestrator_llm.return_value = mock_orch_response
        
        # Mock calendar tool
        mock_calendar_tool = Mock()
        mock_calendar_tool.list_today.return_value = {
            "success": True,
            "events": [
                {"id": "1", "title": "Team Meeting", "start_time": "2024-01-15 10:00 AM"},
            ],
            "count": 1,
        }
        mock_calendar_tool_class.return_value = mock_calendar_tool
        
        # Mock responder LLM
        mock_resp_response = Mock()
        mock_resp_response.content = "You have 1 meeting today: Team Meeting at 10:00 AM."
        mock_responder_llm.return_value = mock_resp_response
        
        # Create graph and run workflow
        graph = create_boss_chat_graph(self.tenant)
        state = initialize_state(
            "What meetings do I have today?",
            tenant=self.tenant
        )
        
        final_state = graph.run(state)
        
        # Verify final response
        self.assertIsNotNone(final_state["final_response"])
        self.assertIn("meeting", final_state["final_response"].lower())
        
        # Verify calendar operation
        calendar_output = final_state["agent_outputs"]["calendar_meeting"]
        self.assertEqual(calendar_output["action"], "list")
        self.assertEqual(calendar_output["status"], "success")
        self.assertEqual(calendar_output["count"], 1)
    
    def test_graph_conditional_routing_calendar_to_message(self):
        """Test conditional routing from calendar_meeting to message_agent."""
        from agents.langgraph.graph import BossChatGraph
        
        graph = BossChatGraph(self.tenant)
        
        # Test state with successful booking that needs invitation
        state = initialize_state("Book a meeting", tenant=self.tenant)
        state["agent_outputs"]["calendar_meeting"] = {
            "action": "book_event",
            "status": "success",
            "success": True,
            "needs_invitation": True,
        }
        
        # Test routing function
        route = graph._should_send_invitation_or_notification(state)
        self.assertEqual(route, "message")
        
        # Test state without invitation needed
        state["agent_outputs"]["calendar_meeting"]["needs_invitation"] = False
        route = graph._should_send_invitation_or_notification(state)
        self.assertEqual(route, "responder")
    
    def test_state_validation(self):
        """Test state validation function."""
        from agents.langgraph.state import validate_state
        
        # Valid state
        valid_state = initialize_state("Hello", tenant=self.tenant)
        self.assertTrue(validate_state(valid_state))
        
        # Invalid state (missing required fields)
        invalid_state = {}
        self.assertFalse(validate_state(invalid_state))
        
        # Invalid state (wrong type for agent_outputs)
        invalid_state2 = {
            "user_message": "Hello",
            "agent_outputs": "not a dict",
            "metadata": {},
        }
        self.assertFalse(validate_state(invalid_state2))
    
    def test_error_aggregation(self):
        """Test error aggregation in state."""
        from agents.langgraph.state import add_error_to_state
        
        state = initialize_state("Test", tenant=self.tenant)
        
        # Add multiple errors
        state = add_error_to_state(state, "calendar_meeting_agent", "Calendar error", "tool_error")
        state = add_error_to_state(state, "message_agent", "Email error", "tool_error")
        
        self.assertEqual(len(state["errors"]), 2)
        self.assertEqual(state["errors"][0]["agent"], "calendar_meeting_agent")
        self.assertEqual(state["errors"][1]["agent"], "message_agent")
    
    def test_tool_result_tracking(self):
        """Test tool result tracking in state."""
        from agents.langgraph.state import add_tool_result
        
        state = initialize_state("Test", tenant=self.tenant)
        
        # Add tool results
        state = add_tool_result(state, "calendar", {"success": True, "events": []})
        state = add_tool_result(state, "email", {"success": True, "message_id": "msg-123"})
        
        self.assertEqual(len(state["tool_results"]), 2)
        self.assertEqual(state["tool_results"][0]["tool"], "calendar")
        self.assertEqual(state["tool_results"][1]["tool"], "email")
    
    @patch('agents.langgraph.orchestrator_agent.LLMProviderFactory.generate_with_tracking')
    def test_orchestrator_fallback_classification(self, mock_llm):
        """Test orchestrator fallback to keyword-based classification."""
        # Mock LLM to raise exception (simulating failure)
        mock_llm.side_effect = Exception("LLM service unavailable")
        
        from agents.langgraph.orchestrator_agent import OrchestratorAgent
        
        agent = OrchestratorAgent(self.tenant)
        state = initialize_state("Book a meeting tomorrow", tenant=self.tenant)
        
        result_state = agent.run(state)
        
        # Should fallback to keyword-based classification
        self.assertIsNotNone(result_state["intent"])
        self.assertIsNotNone(result_state["next_agents"])
        # Should have errors logged
        self.assertGreater(len(result_state.get("errors", [])), 0)
    
    def test_conversation_history_loading(self):
        """Test conversation history is loaded correctly."""
        state = initialize_state(
            "What's next?",
            conversation_id=str(self.conversation.id),
            tenant=self.tenant,
        )
        
        self.assertGreater(len(state["conversation_history"]), 0)
        # Check that history contains previous messages
        history_roles = [msg["role"] for msg in state["conversation_history"]]
        self.assertIn("user", history_roles)
        self.assertIn("assistant", history_roles)


