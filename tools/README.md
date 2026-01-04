# Tool Layer - Phase 1 Implementation

## Overview

The Tool Layer provides a clean interface to calendar, email, and messaging functionality with built-in access control. Tools wrap existing agent functionality and enforce permission-based access based on the access level (public vs boss).

## Architecture

```
Agent (LLM)
    ↓
Tool (with access control)
    ↓
Specialized Agent (Calendar, Email, etc.)
    ↓
External Service (Google Calendar, SMTP, Twilio, etc.)
```

## Key Concepts

### Access Levels

- **`public`**: Limited access - For external users booking meetings
  - Can check availability
  - Can book events
  - Cannot read, update, or delete events
  - Cannot send custom emails
  - No WhatsApp access

- **`boss`**: Full access - For the executive managing their schedule
  - Full calendar access (read, create, update, delete)
  - Can send custom emails
  - Can read emails
  - Can send WhatsApp messages

### Permission Enforcement

All tools inherit from `BaseTool` which provides:
- `get_permissions()` - Defines allowed operations per access level
- `_check_permission(operation)` - Validates operation is allowed before execution
- Raises `PermissionError` if operation is not allowed

## Available Tools

### 1. CalendarTool

Manages calendar events and availability.

**Public Access:**
- `check_availability(preferred_times, duration_minutes)` - Check if time slots are available
- `book_event(contact_name, contact_email, meeting_purpose, preferred_times, ...)` - Book a meeting

**Boss Access (additional):**
- `list_events(start_date, end_date, max_results)` - List events in date range
- `list_today()` - List today's events
- `list_tomorrow()` - List tomorrow's events
- `list_week()` - List this week's events
- `get_event_details(event_id)` - Get event details
- `update_event(event_id, updates)` - Update an event
- `delete_event(event_id)` - Delete an event

**Example Usage:**

```python
from tools import CalendarTool

# Public access
calendar = CalendarTool(tenant=tenant, access_level="public")
result = calendar.check_availability(
    preferred_times=["tomorrow 2pm", "next Monday 10am"],
    duration_minutes=30
)

# Boss access
calendar = CalendarTool(tenant=tenant, access_level="boss")
events = calendar.list_today()
```

### 2. EmailTool

Manages email sending and reading.

**Public Access:**
- `send_confirmation(to_email, to_name, meeting_details)` - Send templated confirmation email

**Boss Access (additional):**
- `send_email(to_email, subject, body, ...)` - Send custom email
- `read_emails(folder, limit, unread_only)` - Read emails from folder

**Example Usage:**

```python
from tools import EmailTool

# Public access - templated only
email = EmailTool(tenant=tenant, access_level="public")
result = email.send_confirmation(
    to_email="user@example.com",
    to_name="John Doe",
    meeting_details={
        "title": "Meeting with Boss",
        "start_time": "2025-11-20 14:00",
        "end_time": "2025-11-20 14:30",
    }
)

# Boss access - custom emails
email = EmailTool(tenant=tenant, access_level="boss")
result = email.send_email(
    to_email="team@company.com",
    subject="Team Meeting Reminder",
    body="Don't forget our team meeting tomorrow at 10am!"
)
```

### 3. WhatsAppTool

Manages WhatsApp messaging.

**Public Access:**
- None (WhatsApp is for internal use only)

**Boss Access:**
- `send_message(to_number, message)` - Send WhatsApp message
- `send_template(to_number, template_name, template_params)` - Send template message

**Example Usage:**

```python
from tools import WhatsAppTool

# Public has NO access - will raise PermissionError
whatsapp_public = WhatsAppTool(tenant=tenant, access_level="public")
# whatsapp_public.send_message("+1234567890", "Hello") # ❌ PermissionError

# Boss access
whatsapp = WhatsAppTool(tenant=tenant, access_level="boss")
result = whatsapp.send_message(
    to_number="+1234567890",
    message="Your meeting has been confirmed for tomorrow at 2pm."
)
```

## Integration with Agents

### Step 1: Initialize Tools in Agent

```python
from tools import CalendarTool, EmailTool, WhatsAppTool

class BossChatAgent:
    def __init__(self, tenant):
        self.tenant = tenant
        
        # Initialize tools with boss access
        self.tools = {
            "calendar": CalendarTool(tenant=tenant, access_level="boss"),
            "email": EmailTool(tenant=tenant, access_level="boss"),
            "whatsapp": WhatsAppTool(tenant=tenant, access_level="boss"),
        }
```

### Step 2: Call Tools from Agent

```python
def handle_calendar_query(self, query):
    """Handle boss calendar query."""
    calendar_tool = self.tools["calendar"]
    
    if "today" in query.lower():
        events = calendar_tool.list_today()
        return self._format_events_response(events)
    
    elif "tomorrow" in query.lower():
        events = calendar_tool.list_tomorrow()
        return self._format_events_response(events)
```

### Step 3: Use Tool Schemas for LLM Function Calling

```python
def get_tool_schemas(self):
    """Get schemas for all available tools."""
    return [
        self.tools["calendar"].get_tool_schema(),
        self.tools["email"].get_tool_schema(),
        self.tools["whatsapp"].get_tool_schema(),
    ]

def execute_tool_call(self, tool_name, operation, params):
    """Execute a tool call from LLM."""
    tool = self.tools.get(tool_name)
    if not tool:
        raise ValueError(f"Tool {tool_name} not found")
    
    method = getattr(tool, operation)
    return method(**params)
```

## Error Handling

### PermissionError

Raised when an operation is not allowed for the current access level.

```python
try:
    calendar_public.delete_event("event-123")
except PermissionError as e:
    print(f"Access denied: {e}")
    # Handle gracefully - inform user they don't have permission
```

### CalendarNotConnected

Raised when calendar operations are attempted but Google Calendar is not connected.

```python
result = calendar_tool.check_availability(["tomorrow 2pm"])
if not result["success"] and result.get("error") == "calendar_not_connected":
    # Prompt user to connect calendar
    return "Please connect your Google Calendar first."
```

## Testing

Run the test script to verify tool layer implementation:

```bash
python manage.py shell < test_tools.py
```

Expected output:
```
Testing Tool Layer - Phase 1
✓ CalendarTool - Public Access
✓ Permission granted: check_availability
✓ Permission correctly denied: delete_event
✓ CalendarTool - Boss Access
✓ Permission granted: delete_event
✓ EmailTool - Access Control
✓ WhatsAppTool - Access Control
Phase 1: Tool Layer - COMPLETE ✅
```

## Future Enhancements

### Additional Tools

- **TaskTool**: Todo list management (boss only)
- **AnalyticsTool**: Reports and insights (boss only)
- **FAQTool**: Answer common questions (public access)
- **DocumentTool**: Document management (boss only)

### Enhanced Features

- **Rate Limiting**: Per-tool rate limits
- **Audit Logging**: Track all tool operations
- **Caching**: Cache frequent operations
- **Async Operations**: Support for long-running tasks

## Notes

- Tools are **wrappers**, not replacements for existing agents
- Access control is enforced at the **tool level**, not agent level
- Each tool method corresponds to a specific operation with defined permissions
- Tool schemas enable **LLM function calling** for intelligent tool selection
- Tools are **tenant-aware** and respect multi-tenancy isolation

## Next Steps

**Phase 2: Coordinator Layer**
- Create `BaseCoordinator`, `PublicCoordinator`, `BossCoordinator`
- Implement LLM-based intent classification and routing
- Wire coordinators to API endpoints

See `../restructuring.md` for full implementation plan.


