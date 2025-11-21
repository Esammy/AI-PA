# Hotfix: Calendar Listing Implementation

## Issue

Boss chat was returning a placeholder message instead of actually listing calendar events:

```json
{
  "response": "To get accurate information, I need to implement the calendar listing feature. For now, please check your Google Calendar directly."
}
```

## Root Cause

The `CalendarTool.list_events()` method was returning a placeholder instead of querying the database for actual events.

## Fix Applied

Updated `tools/calendar_tool.py` to implement `list_events()`:

**Before:**
```python
def list_events(self, start_date, end_date, max_results):
    # TODO: Implement list_events in CalendarAgent
    return {
        "success": True,
        "events": [],
        "message": "Event listing not yet implemented in CalendarAgent",
    }
```

**After:**
```python
def list_events(self, start_date, end_date, max_results):
    # Query database for events
    events = CalendarEvent.objects.for_tenant(self.tenant).filter(
        start_at__gte=start_date,
        start_at__lt=end_date,
        status=CalendarEvent.STATUS_SCHEDULED,
    ).order_by('start_at')[:max_results]
    
    # Format and return events
    return {
        "success": True,
        "events": [...],  # Formatted event list
        "count": len(events),
    }
```

## How It Works Now

1. **Boss asks:** "How many meetings do I have today?"
2. **BossChatAgent detects** calendar query
3. **Calls:** `calendar_tool.list_today()`
4. **Which calls:** `calendar_tool.list_events(today_start, today_end)`
5. **Queries database:** `CalendarEvent.objects.filter(...)`
6. **Returns:** Actual events from database
7. **Agent formats:** "You have X meetings today: ..."

## Testing

### Test with No Events

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/boss/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-id>" \
  -d '{"message": "How many meetings do I have today?"}'
```

**Expected Response:**
```json
{
  "success": true,
  "response": "You have no meetings scheduled for today. Your calendar is clear! 📅",
  "tool_results": {
    "calendar_list_today": {
      "success": true,
      "events": [],
      "count": 0
    }
  }
}
```

### Test with Events

First, create a test event:

```bash
python manage.py shell
```

```python
from tenancy.models import Tenant, CalendarEvent
from django.utils import timezone
from datetime import timedelta

tenant = Tenant.objects.first()

# Create a test event for today
CalendarEvent.objects.create(
    tenant=tenant,
    title="Team Standup",
    description="Daily team sync",
    start_at=timezone.now().replace(hour=10, minute=0, second=0, microsecond=0),
    end_at=timezone.now().replace(hour=10, minute=30, second=0, microsecond=0),
    status=CalendarEvent.STATUS_SCHEDULED,
    timezone="Africa/Lagos",  # Or your timezone
)

CalendarEvent.objects.create(
    tenant=tenant,
    title="Client Call",
    description="Discuss project requirements",
    start_at=timezone.now().replace(hour=14, minute=0, second=0, microsecond=0),
    end_at=timezone.now().replace(hour=15, minute=0, second=0, microsecond=0),
    status=CalendarEvent.STATUS_SCHEDULED,
    timezone="Africa/Lagos",
)

print("Created 2 test events for today")
exit()
```

Now test again:

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/boss/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-id>" \
  -d '{"message": "How many meetings do I have today?"}'
```

**Expected Response:**
```json
{
  "success": true,
  "intent": "query_calendar",
  "agent": "boss_chat_agent",
  "response": "You have 2 meeting(s) today:\n\n- Team Standup at 10:00 AM\n- Client Call at 02:00 PM",
  "conversation_id": "uuid",
  "tool_results": {
    "calendar_list_today": {
      "success": true,
      "events": [
        {
          "id": "uuid",
          "title": "Team Standup",
          "start_time": "2025-11-21 10:00 AM",
          "end_time": "2025-11-21 10:30 AM",
          ...
        },
        {
          "id": "uuid",
          "title": "Client Call",
          "start_time": "2025-11-21 02:00 PM",
          "end_time": "2025-11-21 03:00 PM",
          ...
        }
      ],
      "count": 2
    }
  },
  "error": null
}
```

## What Changed

### Files Modified
- `tools/calendar_tool.py` - Implemented `list_events()` method

### New Functionality
- ✅ `list_today()` - Lists today's events from database
- ✅ `list_tomorrow()` - Lists tomorrow's events from database
- ✅ `list_week()` - Lists this week's events from database
- ✅ `list_events()` - Lists events in any date range from database

### Event Format
Each event includes:
- `id` - Database ID
- `external_id` - Google Calendar ID (if synced)
- `title` - Event title
- `description` - Event description
- `start_time` - Formatted start time (e.g., "10:00 AM")
- `end_time` - Formatted end time
- `start_time_iso` - ISO format for parsing
- `end_time_iso` - ISO format for parsing
- `timezone` - Event timezone
- `attendees` - List of attendee emails
- `status` - Event status

## Important Notes

### Data Source

The tool queries the **database** (`CalendarEvent` model), not Google Calendar API directly.

**This means:**
- ✅ Fast (no API calls)
- ✅ Works offline
- ✅ No rate limits
- ❌ Only shows events that were created through the system
- ❌ Won't show events created directly in Google Calendar

### Syncing with Google Calendar

If you want to show ALL events (including those created in Google Calendar):

1. Implement a sync job that periodically fetches events from Google Calendar API
2. Store them in the database
3. Then `list_events()` will show them

For now, it shows:
- Events booked through the AI-PA system
- Events manually created in the database

### Creating Test Events

**Option 1: Book through API**
```bash
# Use public chat to book a meeting
curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
  -d '{"message": "Book a meeting tomorrow at 2pm"}'
```

**Option 2: Create directly in database**
```python
from tenancy.models import CalendarEvent
from django.utils import timezone

CalendarEvent.objects.create(
    tenant=tenant,
    title="Test Meeting",
    start_at=timezone.now(),
    end_at=timezone.now() + timedelta(hours=1),
    status=CalendarEvent.STATUS_SCHEDULED,
)
```

**Option 3: Connect Google Calendar**
- Events booked through Google Calendar OAuth will be stored in database
- Then they'll show up in `list_events()`

## Status

✅ **FIXED** - Boss chat now shows actual events from database

## Next Steps

1. **Test the fix** - Try boss chat again
2. **Create test events** - Use one of the methods above
3. **Verify response** - Should show actual events
4. **Optional: Implement Google Calendar sync** - To show all calendar events

---

**The boss chat should now work correctly!** 🎉

