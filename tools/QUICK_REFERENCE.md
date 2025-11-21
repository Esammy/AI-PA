# Tool Layer - Quick Reference

## Import Tools

```python
from tools import CalendarTool, EmailTool, WhatsAppTool
```

## Initialize Tools

```python
# Public access (limited permissions)
calendar_public = CalendarTool(tenant=tenant, access_level="public")
email_public = EmailTool(tenant=tenant, access_level="public")
whatsapp_public = WhatsAppTool(tenant=tenant, access_level="public")

# Boss access (full permissions)
calendar_boss = CalendarTool(tenant=tenant, access_level="boss")
email_boss = EmailTool(tenant=tenant, access_level="boss")
whatsapp_boss = WhatsAppTool(tenant=tenant, access_level="boss")
```

## CalendarTool Methods

### Check Availability (Public & Boss)
```python
result = calendar_tool.check_availability(
    preferred_times=["tomorrow 2pm", "next Monday 10am"],
    duration_minutes=30
)
# Returns: {"success": True, "available_slots": [...]}
```

### Book Event (Public & Boss)
```python
result = calendar_tool.book_event(
    contact_name="John Doe",
    contact_email="john@example.com",
    meeting_purpose="Discuss project",
    preferred_times=["tomorrow 2pm"],
    duration_minutes=30
)
# Returns: {"success": True, "meeting_details": {...}}
```

### List Events (Boss Only)
```python
# List today's events
today = calendar_tool.list_today()

# List tomorrow's events
tomorrow = calendar_tool.list_tomorrow()

# List this week's events
week = calendar_tool.list_week()

# List custom date range
events = calendar_tool.list_events(
    start_date=datetime(2025, 11, 20),
    end_date=datetime(2025, 11, 27),
    max_results=10
)
```

### Get Event Details (Boss Only)
```python
event = calendar_tool.get_event_details(event_id="event-123")
```

### Update Event (Boss Only)
```python
result = calendar_tool.update_event(
    event_id="event-123",
    updates={
        "title": "Updated Meeting Title",
        "start_time": "2025-11-20 15:00",
    }
)
```

### Delete Event (Boss Only)
```python
result = calendar_tool.delete_event(event_id="event-123")
```

## EmailTool Methods

### Send Confirmation (Public & Boss)
```python
result = email_tool.send_confirmation(
    to_email="user@example.com",
    to_name="John Doe",
    meeting_details={
        "title": "Meeting with Boss",
        "start_time": "2025-11-20 14:00",
        "end_time": "2025-11-20 14:30",
    }
)
```

### Send Custom Email (Boss Only)
```python
result = email_tool.send_email(
    to_email="team@company.com",
    subject="Team Meeting",
    body="Meeting at 10am tomorrow",
    cc=["manager@company.com"],
    bcc=["archive@company.com"],
)
```

### Read Emails (Boss Only)
```python
emails = email_tool.read_emails(
    folder="inbox",
    limit=10,
    unread_only=True
)
```

## WhatsAppTool Methods

### Send Message (Boss Only)
```python
result = whatsapp_tool.send_message(
    to_number="+1234567890",
    message="Your meeting is confirmed for tomorrow at 2pm."
)
```

### Send Template (Boss Only)
```python
result = whatsapp_tool.send_template(
    to_number="+1234567890",
    template_name="meeting_reminder",
    template_params={"date": "tomorrow", "time": "2pm"}
)
```

## Permission Checking

### Check Available Operations
```python
operations = calendar_tool.get_available_operations()
# Public: ['check_availability', 'book_event']
# Boss: ['check_availability', 'book_event', 'list_events', ...]
```

### Handle Permission Errors
```python
try:
    calendar_public.delete_event("event-123")
except PermissionError as e:
    print(f"Access denied: {e}")
    # Operation 'delete_event' is not allowed for access level 'public'
```

## Get Tool Schema (for LLM)
```python
schema = calendar_tool.get_tool_schema()
# Returns schema for LLM function calling
```

## Access Levels

| Tool      | Public Operations                    | Boss Operations (Additional)                              |
|-----------|--------------------------------------|-----------------------------------------------------------|
| Calendar  | check_availability, book_event       | list_events, list_today, list_tomorrow, list_week,        |
|           |                                      | get_event_details, update_event, delete_event             |
| Email     | send_confirmation                    | send_email, read_emails                                   |
| WhatsApp  | None                                 | send_message, send_template                               |

## Common Patterns

### Pattern 1: Safe Tool Calling
```python
def call_tool_safely(tool, operation, **kwargs):
    """Call tool with error handling."""
    try:
        method = getattr(tool, operation)
        return method(**kwargs)
    except PermissionError as e:
        return {"success": False, "error": "permission_denied", "message": str(e)}
    except Exception as e:
        return {"success": False, "error": str(e)}
```

### Pattern 2: Check Before Call
```python
def check_and_call(tool, operation, **kwargs):
    """Check permission before calling."""
    if operation not in tool.get_available_operations():
        return {"success": False, "error": "Operation not available"}
    
    method = getattr(tool, operation)
    return method(**kwargs)
```

### Pattern 3: Multi-Tool Agent
```python
class MyAgent:
    def __init__(self, tenant, access_level):
        self.tools = {
            "calendar": CalendarTool(tenant, access_level),
            "email": EmailTool(tenant, access_level),
            "whatsapp": WhatsAppTool(tenant, access_level),
        }
    
    def execute(self, tool_name, operation, **kwargs):
        tool = self.tools.get(tool_name)
        if not tool:
            raise ValueError(f"Tool {tool_name} not found")
        
        method = getattr(tool, operation)
        return method(**kwargs)
```

## Tips

1. **Always specify access_level** when creating tools
2. **Handle PermissionError** gracefully in production code
3. **Use tool schemas** for LLM function calling
4. **Check available operations** before calling
5. **Tools are tenant-aware** - Always pass correct tenant
6. **Lazy initialization** - Tools only load agents when needed

## Testing

```bash
# Quick test
python manage.py shell
>>> from tools import CalendarTool
>>> from tenancy.models import Tenant
>>> tenant = Tenant.objects.first()
>>> calendar = CalendarTool(tenant, access_level="public")
>>> calendar.get_available_operations()
['check_availability', 'book_event']

# Full test suite
python manage.py shell < test_tools.py
```


