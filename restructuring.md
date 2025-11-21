# AI-PA System Restructuring Plan

## Current State Analysis

### What's Working
1. **Two separate endpoints exist**: `/api/v1/agents/chat/public/` and `/api/v1/agents/chat/boss/`
2. **Single ChatAgent** handles both roles with different system prompts based on `agent_role` parameter
3. **Orchestrator** is invoked for ALL chat messages (both public and boss)
4. **Orchestrator flow**:
   - Receives message → Chat Agent (extracts structured data) → Planning → Action (executes specialized agents) → Reporting
5. **Specialized agents** (Calendar, Email, Reporting) are called by Orchestrator
6. **Tool access control** is enforced via `CapabilityPolicy` model (boss vs public roles)
7. **Public chat** works well for booking meetings
8. **Boss chat** has hallucination issues because ChatAgent can't call tools directly

### Current Architecture (Simplified)
```
User Message
    ↓
API Endpoint (/public/ or /boss/)
    ↓
Orchestrator.execute()
    ↓
Chat Agent (LLM) - Extracts structured data
    ↓
Orchestrator Planning (LLM) - Decides which agents to call
    ↓
Orchestrator Action - Executes agents
    ├─ Calendar Agent (has tools)
    ├─ Email Agent (has tools)
    └─ Reporting Agent (has tools)
    ↓
Response
```

### Problems
1. **Boss chat can't call tools** - ChatAgent only extracts data, doesn't execute
2. **Orchestrator is always invoked** - Even for simple queries that don't need complex workflows
3. **Shared ChatAgent** - Same agent with different prompts is confusing
4. **No modular agents** - Everything goes through one orchestrator
5. **Tool calling is indirect** - Chat agent → Orchestrator → Specialized agent → Tool

---

## Target Architecture

### Two Independent Systems with Coordinators

```
PUBLIC SYSTEM                           BOSS SYSTEM
=============                           ===========

POST /api/v1/chat/public/              POST /api/v1/chat/boss/
         ↓                                      ↓
  Public Coordinator (LLM)              Boss Coordinator (LLM)
  - Intent classification               - Intent classification
  - Routes to agents                    - Routes to agents
         ↓                                      ↓
    ┌────┴────┐                          ┌─────┴─────┬─────────┐
    ↓         ↓                          ↓           ↓         ↓
Public Chat  [Future]              Boss Chat   Analytics  [Future]
Agent (LLM)  Agents                Agent (LLM) Agent      Agents
    ↓                                   ↓
Tools (Limited)                    Tools (Full)
- calendar                         - calendar
- email                            - email
- whatsapp                         - whatsapp
                                   - tasks
```

### Key Principles
1. **Coordinators are routers** - They classify intent and route to the right agent
2. **Agents are self-sufficient** - Each agent has its own LLM and tools
3. **Tools have access control** - Same tool, different permissions based on access_level
4. **No agent-to-agent calls** - Agents work independently
5. **Orchestrator becomes optional** - Only for complex multi-step workflows

---

## Implementation Plan

### Phase 1: Create Tool Layer with Access Control

**Goal**: Centralize tool implementations with built-in access control

**Files to Create**:
- `ai_assistant/tools/__init__.py`
- `ai_assistant/tools/base_tool.py` - Base class with access control
- `ai_assistant/tools/calendar_tool.py` - Wraps CalendarAgent methods
- `ai_assistant/tools/email_tool.py` - Wraps EmailAgent methods
- `ai_assistant/tools/whatsapp_tool.py` - Wraps notification services

**What to Do**:
1. Create `BaseTool` class with:
   - `__init__(tenant, access_level)` - access_level is "public" or "boss"
   - `get_permissions()` - Returns dict of allowed operations per access level
   - `_check_permission(operation)` - Validates if operation is allowed
   
2. Create tool classes that wrap existing agent functionality:
   - `CalendarTool` - Wraps `CalendarAgent` methods (list_events, check_availability, book_event, etc.)
   - `EmailTool` - Wraps `EmailAgent` methods
   - `WhatsAppTool` - Wraps notification services
   
3. Define permissions per tool:
   - **CalendarTool**:
     - Public: `["check_availability", "book_event"]`
     - Boss: `["check_availability", "book_event", "list_events", "get_event_details", "update_event", "delete_event"]`
   - **EmailTool**:
     - Public: `["send_confirmation"]` (templated only)
     - Boss: `["send_email", "read_emails"]` (full access)

**Note**: Tools are wrappers around existing agents, not replacements. They provide a cleaner interface with built-in access control.

---

### Phase 2: Create Coordinator Layer

**Goal**: Implement intelligent LLM-based routers for each system

**Files to Create**:
- `ai_assistant/agents/coordinators/__init__.py`
- `ai_assistant/agents/coordinators/base_coordinator.py` - Base coordinator class
- `ai_assistant/agents/coordinators/public_coordinator.py` - Public system router
- `ai_assistant/agents/coordinators/boss_coordinator.py` - Boss system router

**What to Do**:

1. **BaseCoordinator** class:
   - `__init__(tenant)` - Initialize with tenant
   - `route(message, conversation_history)` - Main routing method
   - `_classify_intent(message)` - Use LLM to classify intent
   - `_select_agent(intent)` - Map intent to agent name
   - `_execute_agent(agent_name, input_data)` - Execute selected agent

2. **PublicCoordinator**:
   - Available agents: `["public_chat_agent"]` (for now)
   - Intent classification:
     - "query" → public_chat_agent
     - "booking" → public_chat_agent
     - "check_availability" → public_chat_agent
   - Future: Add FAQ agent, support agent
   
3. **BossCoordinator**:
   - Available agents: `["boss_chat_agent"]` (for now)
   - Intent classification:
     - "query_calendar" → boss_chat_agent
     - "list_meetings" → boss_chat_agent
     - "check_availability" → boss_chat_agent
     - "analytics" → analytics_agent (future)
   - Future: Add analytics agent, admin agent, strategy agent

**Coordinator System Prompt** (example):
```
You are a routing agent. Analyze the user's message and decide which agent should handle it.

Available agents:
- boss_chat_agent: Handles calendar queries, meeting information, schedule management

Return JSON:
{
  "intent": "query_calendar",
  "agent": "boss_chat_agent",
  "reasoning": "User is asking about their schedule"
}
```

---

### Phase 3: Create Separate Chat Agents

**Goal**: Split ChatAgent into PublicChatAgent and BossChatAgent with tool access

**Files to Create**:
- `ai_assistant/agents/public_chat_agent.py`
- `ai_assistant/agents/boss_chat_agent.py`

**Files to Keep**:
- `ai_assistant/agents/chat_agent.py` - Keep for backward compatibility (deprecated)

**What to Do**:

1. **PublicChatAgent**:
   - Copy from existing `ChatAgent`
   - Initialize with tools: `CalendarTool(tenant, access_level="public")`
   - System prompt: Current public assistant prompt
   - Behavior:
     - Conversation management (gather booking info)
     - Can check availability directly via CalendarTool
     - Can book meetings directly via CalendarTool
     - No need to invoke orchestrator for simple bookings
   
2. **BossChatAgent**:
   - Copy from existing `ChatAgent`
   - Initialize with tools: `CalendarTool(tenant, access_level="boss")`
   - System prompt: Current boss assistant prompt
   - Behavior:
     - Query calendar directly via CalendarTool
     - List meetings via CalendarTool
     - Check availability via CalendarTool
     - NO booking (boss doesn't book with themselves)
     - Direct tool calling (no orchestrator)
   
3. **Tool Calling Implementation**:
   - Add `_call_tool(tool_name, method, **kwargs)` method to agents
   - Example:
     ```python
     def _call_tool(self, tool_name, method, **kwargs):
         tool = self.tools.get(tool_name)
         if not tool:
             raise ValueError(f"Tool {tool_name} not available")
         
         tool_method = getattr(tool, method)
         return tool_method(**kwargs)
     ```
   
4. **LLM Function Calling** (optional enhancement):
   - Use LLM function calling to let agent decide which tool to call
   - Define tool schemas for LLM
   - Agent analyzes message → LLM suggests tool call → Execute tool → Return result

---

### Phase 4: Update API Views

**Goal**: Wire coordinators to endpoints

**Files to Modify**:
- `ai_assistant/agents/views.py`

**What to Do**:

1. **Update PublicChatView**:
   ```python
   def post(self, request):
       # ... validation ...
       
       # Create coordinator
       coordinator = PublicCoordinator(tenant=tenant)
       
       # Route message
       result = coordinator.route(
           message=message,
           conversation_id=conversation_id,
       )
       
       return Response(result)
   ```

2. **Update BossChatView**:
   ```python
   def post(self, request):
       # ... validation ...
       
       # Create coordinator
       coordinator = BossCoordinator(tenant=tenant)
       
       # Route message
       result = coordinator.route(
           message=message,
           conversation_id=conversation_id,
       )
       
       return Response(result)
   ```

3. **Keep old ChatView** for backward compatibility (mark as deprecated)

---

### Phase 5: Refactor Orchestrator (Optional)

**Goal**: Make orchestrator optional for complex workflows only

**Files to Modify**:
- `ai_assistant/agents/orchestrator/core.py`

**What to Do**:

1. **Simplify Orchestrator**:
   - Remove chat agent invocation from orchestrator
   - Orchestrator should only be invoked with structured data (not raw messages)
   - Focus on multi-step workflows (book + email + notify)
   
2. **Make Orchestrator an Agent** (optional):
   - Rename to `WorkflowAgent`
   - Coordinators can route to it for complex workflows
   - Example: "Reschedule all meetings tomorrow" → WorkflowAgent

3. **When to use Orchestrator**:
   - Complex multi-step workflows
   - Coordination between multiple specialized agents
   - NOT for simple queries or single-action tasks

---

## Migration Strategy

### Step 1: Implement in Parallel
- Create new coordinator and agent classes
- Keep existing orchestrator working
- New endpoints use coordinators
- Old endpoints still work

### Step 2: Test New Architecture
- Test public chat with PublicCoordinator
- Test boss chat with BossCoordinator
- Verify tool access control
- Ensure no breaking changes

### Step 3: Deprecate Old Flow
- Mark old ChatView as deprecated
- Update documentation
- Gradually migrate users

### Step 4: Clean Up (Future)
- Remove old orchestrator chat flow
- Remove shared ChatAgent
- Keep only coordinator-based architecture

---

## File Structure (After Restructuring)

```
ai_assistant/
├── agents/
│   ├── coordinators/              # NEW: Routing layer
│   │   ├── __init__.py
│   │   ├── base_coordinator.py
│   │   ├── public_coordinator.py
│   │   └── boss_coordinator.py
│   │
│   ├── public_chat_agent.py       # NEW: Public conversation agent
│   ├── boss_chat_agent.py         # NEW: Boss conversation agent
│   ├── chat_agent.py              # KEEP: Backward compatibility (deprecated)
│   │
│   ├── orchestrator/              # EXISTING: Keep for complex workflows
│   │   ├── core.py
│   │   ├── planning.py
│   │   ├── execution.py
│   │   ├── policy.py
│   │   └── formatters.py
│   │
│   ├── calendar_agent.py          # EXISTING: Keep (wrapped by tools)
│   ├── email_agent.py             # EXISTING: Keep (wrapped by tools)
│   ├── reporting_agent.py         # EXISTING: Keep (wrapped by tools)
│   └── context_agent.py           # EXISTING: Keep
│
├── tools/                         # NEW: Tool layer with access control
│   ├── __init__.py
│   ├── base_tool.py
│   ├── calendar_tool.py
│   ├── email_tool.py
│   └── whatsapp_tool.py
│
└── ...
```

---

## Key Decisions

### 1. Coordinator LLM Model
**Decision**: Use same LLM model as agents for consistency
**Reasoning**: Routing is critical, worth the extra cost for accuracy

### 2. Conversation History
**Decision**: Pass last 10 messages to agents
**Reasoning**: Balances context with token usage

### 3. Orchestrator Invocation
**Decision**: Coordinators decide when to invoke orchestrator
**Reasoning**: Keeps orchestrator as optional workflow engine

### 4. Error Handling
**Decision**: If agent fails, coordinator returns error (no retry)
**Reasoning**: Simpler, user can retry manually

### 5. Backward Compatibility
**Decision**: Keep old endpoints during migration
**Reasoning**: Gradual migration, no breaking changes

---

## Testing Plan

### Phase 1: Tool Layer
- Test CalendarTool with public access (should only allow check_availability, book_event)
- Test CalendarTool with boss access (should allow all operations)
- Test permission errors (public trying to delete event)

### Phase 2: Coordinators
- Test PublicCoordinator routing (all messages go to public_chat_agent for now)
- Test BossCoordinator routing (all messages go to boss_chat_agent for now)
- Test intent classification accuracy

### Phase 3: Chat Agents
- Test PublicChatAgent conversation flow
- Test PublicChatAgent tool calling (check availability, book meeting)
- Test BossChatAgent tool calling (list events, check availability)
- Test BossChatAgent doesn't hallucinate (uses real tools)

### Phase 4: Integration
- Test full public booking flow (message → coordinator → agent → tools → response)
- Test full boss query flow (message → coordinator → agent → tools → response)
- Test access control (public can't delete events)

### Phase 5: Edge Cases
- Test concurrent bookings (race conditions)
- Test calendar not connected
- Test LLM failures
- Test tool permission errors

---

## Success Criteria

1. ✅ Boss chat no longer hallucinates (uses real calendar tools)
2. ✅ Public chat can book meetings without orchestrator
3. ✅ Tool access control works (public can't delete events)
4. ✅ Coordinators route correctly
5. ✅ No breaking changes to existing functionality
6. ✅ Clean, modular architecture for future expansion

---

## Future Enhancements

### Public System
- Add FAQ Agent (answers common questions)
- Add Support Agent (handles issues)
- Add Feedback Agent (collects user feedback)

### Boss System
- Add Analytics Agent (reports, insights, metrics)
- Add Admin Agent (user management, settings)
- Add Strategy Agent (recommendations, planning)
- Add Task Agent (todo management, reminders)

### Infrastructure
- Add Redis for distributed state management
- Add async task queue for long-running operations
- Add webhook support for external integrations
- Add voice interface (Twilio, speech-to-text)

---

## Notes

- **Do NOT break existing functionality** - Keep old orchestrator working
- **Implement incrementally** - Test each phase before moving to next
- **Focus on modularity** - Each agent should be independent
- **Tool access control is critical** - Security by design
- **Coordinators are simple routers** - Don't overengineer
- **Boss chat is priority** - Fix hallucination issue first
