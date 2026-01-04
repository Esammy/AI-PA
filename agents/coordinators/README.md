# Coordinator Layer - Phase 2 Implementation

## Overview

The Coordinator Layer provides intelligent message routing using LLM-based intent classification. Coordinators analyze user messages, determine intent, and route to the appropriate specialized agent.

## Architecture

```
User Message
    ↓
Coordinator (LLM-based routing)
    ↓ [Intent Classification]
    ↓
Selected Agent
    ↓
Response
```

## Key Concepts

### What is a Coordinator?

A **Coordinator** is an intelligent router that:
1. Receives a user message
2. Uses LLM to classify the intent
3. Selects the appropriate agent to handle the request
4. Executes the agent and returns the response

Coordinators are **NOT** agents themselves - they are routing layers that delegate to specialized agents.

### Two Coordinator Systems

1. **PublicCoordinator**: Routes messages from external users booking meetings
   - Access level: `public` (limited permissions)
   - Current agents: `public_chat_agent`
   - Future: FAQ agent, support agent

2. **BossCoordinator**: Routes messages from the executive managing their schedule
   - Access level: `boss` (full permissions)
   - Current agents: `boss_chat_agent`
   - Future: Analytics agent, admin agent, strategy agent, task agent

## Available Coordinators

### 1. PublicCoordinator

Routes messages for external users trying to book meetings.

**Available Agents:**
- `public_chat_agent`: Handles conversations and meeting bookings

**Example Routing:**
- "I want to book a meeting" → `public_chat_agent`
- "Is the boss available tomorrow?" → `public_chat_agent`
- "Can I schedule an appointment?" → `public_chat_agent`

**Usage:**

```python
from agents.coordinators import PublicCoordinator

coordinator = PublicCoordinator(tenant=tenant)

result = coordinator.route(
    message="I want to book a meeting tomorrow at 2pm",
    conversation_id=None  # Optional
)

print(result["response"])  # Agent's response
print(result["intent"])    # Classified intent
print(result["agent"])     # Selected agent
```

### 2. BossCoordinator

Routes messages for the executive managing their schedule.

**Available Agents:**
- `boss_chat_agent`: Handles calendar queries and schedule management

**Example Routing:**
- "How many meetings do I have today?" → `boss_chat_agent`
- "What's on my calendar tomorrow?" → `boss_chat_agent`
- "Am I free at 2pm?" → `boss_chat_agent`

**Usage:**

```python
from agents.coordinators import BossCoordinator

coordinator = BossCoordinator(tenant=tenant)

result = coordinator.route(
    message="How many meetings do I have today?",
    conversation_id=None  # Optional
)

print(result["response"])  # Agent's response
print(result["intent"])    # Classified intent
print(result["agent"])     # Selected agent
```

## How Intent Classification Works

### Step 1: Coordinator Receives Message

```python
result = coordinator.route(message="I want to book a meeting")
```

### Step 2: LLM Classifies Intent

The coordinator sends the message to an LLM with:
- **System Prompt**: Describes the coordinator's role and available agents
- **User Prompt**: Contains the message and asks for intent classification

Example LLM prompt:
```
Analyze this user message and determine the intent and which agent should handle it.

User message: "I want to book a meeting"

Available agents:
- public_chat_agent: Handles conversations and meeting bookings

Respond with JSON:
{
    "intent": "booking_request",
    "agent": "public_chat_agent",
    "reasoning": "User explicitly wants to book a meeting"
}
```

### Step 3: Coordinator Executes Selected Agent

```python
agent = AgentFactory.create_agent("public_chat_agent", tenant=tenant)
result = agent.execute({"message": "I want to book a meeting"})
```

### Step 4: Return Response

```python
{
    "success": True,
    "intent": "booking_request",
    "agent": "public_chat_agent",
    "reasoning": "User explicitly wants to book a meeting",
    "response": "I'd be happy to help you book a meeting! ...",
    "conversation_id": "uuid",
}
```

## Response Format

All coordinators return a consistent response format:

```python
{
    "success": bool,              # Whether routing succeeded
    "request_id": str,            # Unique request ID for tracking
    "intent": str,                # Classified intent
    "agent": str,                 # Selected agent name
    "reasoning": str,             # Why this agent was selected
    "response": str,              # Agent's response to user
    "conversation_id": str,       # Conversation ID (for continuity)
    "needs_more_info": bool,      # Whether agent needs more info
    "agent_results": dict,        # Detailed agent execution results
    "error": str | None,          # Error message if failed
}
```

## Adding New Agents

To add a new agent to a coordinator:

### Step 1: Implement the Agent

```python
# agents/faq_agent.py
class FAQAgent(BaseAgent):
    def execute(self, input_data):
        # ... implementation
        pass
```

### Step 2: Register in AgentFactory

```python
# agents/factory.py
AGENT_REGISTRY = {
    # ... existing agents
    "faq": FAQAgent,
}
```

### Step 3: Add to Coordinator

```python
# agents/coordinators/public_coordinator.py
def get_available_agents(self):
    return {
        "public_chat_agent": "Handles conversations and bookings",
        "faq_agent": "Answers frequently asked questions",  # NEW
    }
```

### Step 4: Update System Prompt (Optional)

```python
def get_system_prompt(self):
    return """...
    
Available intents and routing:
- Booking requests → public_chat_agent
- FAQ questions → faq_agent  # NEW
...
"""
```

That's it! The coordinator will now route FAQ questions to the new agent.

## Error Handling

### Graceful Degradation

If intent classification fails, coordinators fall back to a default agent:

```python
try:
    intent_result = self._classify_intent(message)
except Exception as e:
    # Fallback to default agent
    default_agent = list(self.get_available_agents().keys())[0]
    intent_result = {
        "intent": "general",
        "agent": default_agent,
        "reasoning": f"Fallback due to error: {str(e)}"
    }
```

### Invalid Agent Selection

If LLM selects an invalid agent, coordinator corrects it:

```python
if selected_agent not in available_agents:
    logger.warning(f"Invalid agent '{selected_agent}', using default")
    selected_agent = list(available_agents.keys())[0]
```

### Agent Execution Errors

If agent execution fails, coordinator returns error response:

```python
{
    "success": False,
    "error": "Agent execution failed: ...",
    "response": "I encountered an error processing your request. Please try again."
}
```

## Logging and Analytics

Coordinators log all routing decisions for analytics:

```python
AgentExecution.objects.create(
    tenant=tenant,
    name="Coordinator: PublicCoordinator",
    agent_type="coordinator",
    status="completed",
    input_payload={"message": "...", "intent": "..."},
    output_payload={"agent": "...", "reasoning": "..."},
)
```

This enables:
- Tracking routing accuracy
- Identifying misrouted messages
- Optimizing intent classification
- Understanding user behavior

## Testing

Run the test script to verify coordinator implementation:

```bash
python manage.py shell < test_coordinators.py
```

Expected output:
```
Testing Coordinator Layer - Phase 2
✓ PublicCoordinator - Available Agents
✓ BossCoordinator - Available Agents
✓ System prompts generated
✓ Intent classification structure defined
✓ Error handling implemented
Phase 2: Coordinator Layer - COMPLETE ✅
```

## Integration with API Views

Coordinators are designed to be called directly from API views:

```python
# agents/views.py
from agents.coordinators import PublicCoordinator

class PublicChatView(APIView):
    def post(self, request):
        coordinator = PublicCoordinator(tenant=request.tenant)
        result = coordinator.route(
            message=request.data.get("message"),
            conversation_id=request.data.get("conversation_id")
        )
        return Response(result)
```

See Phase 4 for full API integration.

## Future Enhancements

### 1. Multi-Agent Workflows

For complex requests requiring multiple agents:

```python
# Coordinator detects multi-step workflow
if intent == "complex_booking":
    # Route to workflow orchestrator
    return self._execute_workflow([
        ("public_chat_agent", "gather_info"),
        ("calendar_agent", "check_availability"),
        ("email_agent", "send_confirmation"),
    ])
```

### 2. Context-Aware Routing

Use conversation history for better routing:

```python
def _classify_intent(self, message, conversation_id):
    # Load conversation history
    history = self._get_conversation_history(conversation_id)
    
    # Include history in LLM prompt
    prompt = f"Previous messages: {history}\nCurrent message: {message}"
```

### 3. Confidence Scores

Return confidence scores for routing decisions:

```python
{
    "intent": "booking_request",
    "agent": "public_chat_agent",
    "confidence": 0.95,  # High confidence
    "reasoning": "..."
}
```

### 4. A/B Testing

Test different routing strategies:

```python
if self.tenant.feature_flags.get("new_routing"):
    # Use new routing logic
    pass
else:
    # Use old routing logic
    pass
```

## Best Practices

1. **Keep coordinators simple** - They should only route, not process
2. **Use clear agent descriptions** - Helps LLM make better routing decisions
3. **Log all routing decisions** - Essential for debugging and optimization
4. **Handle errors gracefully** - Always provide fallback behavior
5. **Monitor routing accuracy** - Track and improve over time
6. **Test with real messages** - Ensure routing works as expected

## Notes

- Coordinators are **routers**, not **agents**
- They use **LLM for intent classification**, not rule-based routing
- Each system (public/boss) has its **own coordinator**
- Coordinators enforce **access levels** (public vs boss)
- Routing decisions are **logged** for analytics
- **Backward compatible** - Currently delegates to orchestrator

## Next Steps

**Phase 3: Create Separate Chat Agents**
- Create `PublicChatAgent` with tools (public access)
- Create `BossChatAgent` with tools (boss access)
- Agents can call tools directly (no orchestrator)

See `../../restructuring.md` for full implementation plan.

