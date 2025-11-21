# Coordinator Layer - Quick Reference

## Import Coordinators

```python
from agents.coordinators import PublicCoordinator, BossCoordinator
```

## Initialize Coordinators

```python
# Public coordinator (for external users)
public_coordinator = PublicCoordinator(tenant=tenant)

# Boss coordinator (for executive)
boss_coordinator = BossCoordinator(tenant=tenant)
```

## Route Messages

### Public System

```python
result = public_coordinator.route(
    message="I want to book a meeting tomorrow at 2pm",
    conversation_id=None  # Optional, for continuing conversations
)

# Access response
print(result["response"])       # "I'd be happy to help you book..."
print(result["intent"])         # "booking_request"
print(result["agent"])          # "public_chat_agent"
print(result["reasoning"])      # "User explicitly wants to book..."
print(result["conversation_id"]) # UUID for conversation tracking
```

### Boss System

```python
result = boss_coordinator.route(
    message="How many meetings do I have today?",
    conversation_id=None
)

# Access response
print(result["response"])       # "Let me check your calendar..."
print(result["intent"])         # "query_calendar"
print(result["agent"])          # "boss_chat_agent"
```

## Response Format

```python
{
    "success": True,                    # Whether routing succeeded
    "request_id": "uuid",               # Unique request ID
    "intent": "booking_request",        # Classified intent
    "agent": "public_chat_agent",       # Selected agent
    "reasoning": "User wants to book",  # Why this agent
    "response": "I'd be happy to...",   # Agent's response
    "conversation_id": "uuid",          # Conversation ID
    "needs_more_info": False,           # Whether more info needed
    "agent_results": {},                # Detailed results
    "error": None,                      # Error if failed
}
```

## Check Available Agents

```python
# Public agents
agents = public_coordinator.get_available_agents()
# Returns: {"public_chat_agent": "Handles conversations..."}

# Boss agents
agents = boss_coordinator.get_available_agents()
# Returns: {"boss_chat_agent": "Handles calendar queries..."}
```

## Get System Prompt

```python
# Public system prompt
prompt = public_coordinator.get_system_prompt()
# Returns: "You are a routing coordinator for..."

# Boss system prompt
prompt = boss_coordinator.get_system_prompt()
# Returns: "You are a routing coordinator for..."
```

## Error Handling

```python
try:
    result = coordinator.route(message="...")
    
    if result["success"]:
        print(result["response"])
    else:
        print(f"Error: {result['error']}")
        
except Exception as e:
    print(f"Coordinator failed: {e}")
```

## Common Patterns

### Pattern 1: Simple Routing

```python
def handle_message(tenant, message):
    coordinator = PublicCoordinator(tenant=tenant)
    result = coordinator.route(message=message)
    return result["response"]
```

### Pattern 2: Conversation Continuity

```python
def handle_conversation(tenant, message, conversation_id):
    coordinator = PublicCoordinator(tenant=tenant)
    result = coordinator.route(
        message=message,
        conversation_id=conversation_id
    )
    return {
        "response": result["response"],
        "conversation_id": result["conversation_id"],
    }
```

### Pattern 3: API View Integration

```python
from rest_framework.views import APIView
from rest_framework.response import Response
from agents.coordinators import PublicCoordinator

class PublicChatView(APIView):
    def post(self, request):
        coordinator = PublicCoordinator(tenant=request.tenant)
        result = coordinator.route(
            message=request.data.get("message"),
            conversation_id=request.data.get("conversation_id")
        )
        return Response({
            "success": result["success"],
            "response": result["response"],
            "conversation_id": result["conversation_id"],
        })
```

### Pattern 4: Error Handling with Fallback

```python
def safe_route(coordinator, message):
    try:
        result = coordinator.route(message=message)
        if result["success"]:
            return result["response"]
        else:
            return "I'm having trouble processing your request. Please try again."
    except Exception as e:
        logger.error(f"Routing failed: {e}")
        return "I encountered an error. Please contact support."
```

## Routing Examples

### Public Coordinator

| User Message | Intent | Agent | Reasoning |
|--------------|--------|-------|-----------|
| "I want to book a meeting" | booking_request | public_chat_agent | User explicitly wants to book |
| "Is the boss available tomorrow?" | availability_query | public_chat_agent | User asking about availability |
| "Can I schedule an appointment?" | booking_request | public_chat_agent | User wants to schedule |
| "What times are available?" | availability_query | public_chat_agent | User checking availability |

### Boss Coordinator

| User Message | Intent | Agent | Reasoning |
|--------------|--------|-------|-----------|
| "How many meetings today?" | query_calendar | boss_chat_agent | Boss asking about schedule |
| "What's on my calendar?" | query_calendar | boss_chat_agent | Boss wants schedule overview |
| "Am I free at 2pm?" | check_availability | boss_chat_agent | Boss checking availability |
| "Show me tomorrow's meetings" | query_calendar | boss_chat_agent | Boss wants meeting list |

## Coordinator Comparison

| Feature | PublicCoordinator | BossCoordinator |
|---------|-------------------|-----------------|
| **Purpose** | Route external users | Route executive |
| **Access Level** | public (limited) | boss (full) |
| **Current Agents** | 1 (public_chat_agent) | 1 (boss_chat_agent) |
| **Future Agents** | FAQ, support | Analytics, admin, strategy, tasks |
| **Use Case** | Meeting bookings | Schedule management |

## Testing

```bash
# Quick test
python manage.py shell
>>> from agents.coordinators import PublicCoordinator
>>> from tenancy.models import Tenant
>>> tenant = Tenant.objects.first()
>>> coordinator = PublicCoordinator(tenant)
>>> coordinator.get_available_agents()
{'public_chat_agent': '...'}

# Full test suite
python manage.py shell < test_coordinators.py
```

## Tips

1. **Always pass tenant** - Coordinators are tenant-aware
2. **Use conversation_id** - For conversation continuity
3. **Handle errors gracefully** - Check `result["success"]`
4. **Log routing decisions** - Automatically logged to database
5. **Monitor intent accuracy** - Review logs to optimize routing
6. **Keep messages clear** - Better messages = better routing

## Common Issues

### Issue 1: LLM API Key Not Set

```python
# Error: LLM provider not available
# Solution: Set LLM API keys in .env file
GROQ_API_KEY=your_key_here
```

### Issue 2: Invalid Agent Selected

```python
# Coordinator automatically falls back to default agent
# Check logs for warnings about invalid agent selection
```

### Issue 3: Intent Classification Fails

```python
# Coordinator uses fallback routing
# Check LLM response in logs for debugging
```

## Next Steps

1. **Wire to API views** (Phase 4)
2. **Test with real messages**
3. **Monitor routing accuracy**
4. **Add more agents as needed**
5. **Optimize system prompts**

## See Also

- `README.md` - Full documentation
- `../../restructuring.md` - Overall implementation plan
- `../../tools/README.md` - Tool layer documentation

