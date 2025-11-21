# Setup and Testing Guide

## Prerequisites

Before testing the new endpoints, you need to ensure the following are set up correctly:

## 1. Database Migrations

The restructuring added new fields to the `Conversation` model. Run migrations:

```bash
# Navigate to project directory
cd ai_assistant

# Activate virtual environment
.venv\Scripts\activate

# Create migrations for new fields
python manage.py makemigrations tenancy

# Apply migrations
python manage.py migrate

# Create cache table (if not already created)
python manage.py createcachetable
```

**Expected output:**
```
Applying tenancy.XXXX_add_messages_field... OK
```

## 2. Environment Variables

Ensure all required environment variables are set in your `.env` file:

### Required Variables

```bash
# Django
DJANGO_SECRET_KEY=your-secret-key-here
DJANGO_DEBUG=True

# Database
DATABASE_URL=postgresql://user:password@localhost:5432/ai_pa_db

# Supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=your-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key

# LLM Provider (at least one required)
LLM_PRIMARY_PROVIDER=groq
GROQ_API_KEY=your-groq-api-key-here

# OR use OpenAI
# LLM_PRIMARY_PROVIDER=openai
# OPENAI_API_KEY=your-openai-api-key-here

# Encryption (CRITICAL!)
FIELD_ENCRYPTION_KEY=your-fernet-key-here

# Google OAuth (for calendar integration)
GOOGLE_OAUTH_CLIENT_ID=your-client-id
GOOGLE_OAUTH_CLIENT_SECRET=your-client-secret
GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8000/api/v1/services/calendar/google/callback/
```

### Generate Encryption Key

If you haven't set `FIELD_ENCRYPTION_KEY`:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copy the output and add to `.env`:
```bash
FIELD_ENCRYPTION_KEY=<generated-key-here>
```

## 3. Verify Configuration

Run the configuration validator:

```bash
python manage.py shell
>>> from core.validation import ConfigurationValidator
>>> ConfigurationValidator.validate_and_exit_on_error()
>>> ConfigurationValidator.print_configuration_summary()
>>> exit()
```

**Expected output:**
```
✓ Application configuration validated successfully.
--- Application Configuration Summary (DEBUG) ---
DJANGO_SECRET_KEY: SET
DATABASE_URL: postgresql://...
SUPABASE_URL: https://...
LLM_PRIMARY_PROVIDER: groq
GROQ_API_KEY: SET
FIELD_ENCRYPTION_KEY: SET
...
```

## 4. Create Test Tenant

You need at least one tenant to test with:

```bash
python manage.py shell
```

```python
from tenancy.models import Tenant

# Create a test tenant
tenant = Tenant.objects.create(
    name="Test Company",
    slug="test-company",
    is_active=True,
)

print(f"Created tenant: {tenant.name} (ID: {tenant.id})")
print(f"External ID: {tenant.external_id}")

# Save the external_id for API testing
exit()
```

**Note the `external_id`** - you'll need this for API requests!

## 5. Connect Google Calendar (Optional but Recommended)

For boss chat to work properly (listing meetings), connect Google Calendar:

### Step 1: Get OAuth URL

```bash
curl -X GET "http://localhost:8000/api/v1/services/calendar/google/connect/" \
  -H "X-Tenant-ID: <your-tenant-external-id>"
```

### Step 2: Visit the URL

Open the returned URL in your browser and authorize the app.

### Step 3: Verify Connection

```bash
python manage.py shell
```

```python
from tenancy.models import Tenant, ServiceConnection

tenant = Tenant.objects.first()
connection = ServiceConnection.objects.for_tenant(tenant).filter(
    service_type=ServiceConnection.SERVICE_GOOGLE_CALENDAR,
    is_active=True
).first()

if connection:
    print("✓ Google Calendar connected!")
    print(f"  Provider: {connection.provider}")
    print(f"  Status: {'Active' if connection.is_active else 'Inactive'}")
else:
    print("❌ Google Calendar not connected")
    print("   Boss chat will work but won't show real meetings")

exit()
```

## 6. Start Development Server

```bash
# Make sure you're in the ai_assistant directory
cd ai_assistant

# Activate virtual environment (if not already)
.venv\Scripts\activate

# Start server
python manage.py runserver
```

**Expected output:**
```
Starting development server at http://127.0.0.1:8000/
Quit the server with CTRL-BREAK.
```

## 7. Test Basic Connectivity

Open a new terminal and test the server is running:

```bash
curl http://localhost:8000/api/v1/agents/status/
```

**Expected response:**
```json
{
  "orchestrator_status": "active",
  "recent_executions": [],
  "total_executions": 0
}
```

---

## Testing the New Endpoints

Now you're ready to test! Here are the test scenarios:

### Test 1: Public Chat - Simple Query

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-external-id>" \
  -d '{
    "message": "Hello, I want to book a meeting"
  }'
```

**Expected response:**
```json
{
  "success": true,
  "request_id": "uuid",
  "intent": "booking_request",
  "agent": "public_chat_agent",
  "response": "I'd be happy to help you book a meeting with Test Company! To get started, could you please provide:\n1. Your name\n2. Your email address\n3. What the meeting is about\n4. Your preferred date and time",
  "conversation_id": "uuid",
  "needs_more_info": true,
  "agent_results": {},
  "error": null
}
```

### Test 2: Public Chat - Continue Conversation

Use the `conversation_id` from Test 1:

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-external-id>" \
  -d '{
    "message": "My name is John Doe, email is john@example.com",
    "conversation_id": "<conversation-id-from-test-1>"
  }'
```

**Expected response:**
```json
{
  "success": true,
  "intent": "booking_request",
  "agent": "public_chat_agent",
  "response": "Great! Thanks John. Now, what would you like to discuss in the meeting, and when would you prefer to meet?",
  "conversation_id": "same-uuid",
  "needs_more_info": true
}
```

### Test 3: Boss Chat - List Today's Meetings

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/boss/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-external-id>" \
  -d '{
    "message": "How many meetings do I have today?"
  }'
```

**Expected response (if calendar connected):**
```json
{
  "success": true,
  "request_id": "uuid",
  "intent": "query_calendar",
  "agent": "boss_chat_agent",
  "response": "You have 3 meeting(s) today:\n\n- Team Standup at 10:00 AM\n- Client Call at 2:00 PM\n- Strategy Meeting at 4:00 PM",
  "conversation_id": "uuid",
  "tool_results": {
    "calendar_list_today": {
      "success": true,
      "events": [...]
    }
  },
  "error": null
}
```

**Expected response (if calendar NOT connected):**
```json
{
  "success": true,
  "response": "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet. Please connect your calendar first.",
  "tool_results": {
    "calendar_connected": false
  }
}
```

### Test 4: Boss Chat - List Tomorrow's Meetings

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/boss/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-external-id>" \
  -d '{
    "message": "What meetings do I have tomorrow?"
  }'
```

### Test 5: Boss Chat - List This Week's Meetings

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/boss/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-external-id>" \
  -d '{
    "message": "Show me my meetings for this week"
  }'
```

### Test 6: Rate Limiting (Public Chat)

Run this command 31 times quickly:

```bash
for i in {1..31}; do
  curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
    -H "Content-Type: application/json" \
    -H "X-Tenant-ID: <your-tenant-external-id>" \
    -d '{"message": "test"}' \
    -w "\nStatus: %{http_code}\n"
done
```

**Expected:** First 30 requests succeed (200), 31st fails (429 Too Many Requests)

### Test 7: Legacy Endpoint (Deprecated)

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-external-id>" \
  -d '{
    "message": "Hello"
  }'
```

**Expected response:**
```json
{
  "success": true,
  "chat_response": "...",
  "_deprecated": true,
  "_migration_notice": "Please use /api/v1/agents/chat/public/ instead"
}
```

**Check server logs:**
```
WARNING Legacy ChatView used. Please migrate to PublicChatView...
```

---

## Testing with Python

Create a test script `test_endpoints.py`:

```python
import requests
import json

BASE_URL = "http://localhost:8000"
TENANT_ID = "your-tenant-external-id-here"

def test_public_chat():
    """Test public chat endpoint."""
    print("\n=== Testing Public Chat ===")
    
    response = requests.post(
        f"{BASE_URL}/api/v1/agents/chat/public/",
        headers={
            "Content-Type": "application/json",
            "X-Tenant-ID": TENANT_ID,
        },
        json={
            "message": "I want to book a meeting"
        }
    )
    
    print(f"Status: {response.status_code}")
    data = response.json()
    print(f"Success: {data.get('success')}")
    print(f"Intent: {data.get('intent')}")
    print(f"Agent: {data.get('agent')}")
    print(f"Response: {data.get('response')[:100]}...")
    
    return data.get('conversation_id')

def test_boss_chat():
    """Test boss chat endpoint."""
    print("\n=== Testing Boss Chat ===")
    
    response = requests.post(
        f"{BASE_URL}/api/v1/agents/chat/boss/",
        headers={
            "Content-Type": "application/json",
            "X-Tenant-ID": TENANT_ID,
        },
        json={
            "message": "How many meetings do I have today?"
        }
    )
    
    print(f"Status: {response.status_code}")
    data = response.json()
    print(f"Success: {data.get('success')}")
    print(f"Intent: {data.get('intent')}")
    print(f"Agent: {data.get('agent')}")
    print(f"Response: {data.get('response')[:100]}...")
    print(f"Tool Results: {list(data.get('tool_results', {}).keys())}")

if __name__ == "__main__":
    test_public_chat()
    test_boss_chat()
```

Run it:
```bash
python test_endpoints.py
```

---

## Troubleshooting

### Issue 1: "Tenant not found"

**Problem:** API returns `{"error": "Tenant not found"}`

**Solution:**
1. Verify tenant exists: `python manage.py shell` → `Tenant.objects.all()`
2. Check you're using `external_id`, not `id`
3. Ensure `X-Tenant-ID` header is set correctly

### Issue 2: "FIELD_ENCRYPTION_KEY is required"

**Problem:** Server won't start

**Solution:**
1. Generate key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
2. Add to `.env`: `FIELD_ENCRYPTION_KEY=<generated-key>`
3. Restart server

### Issue 3: "No module named 'tools'"

**Problem:** Import error when testing

**Solution:**
```bash
# Make sure you're in the ai_assistant directory
cd ai_assistant

# Verify Python path
python manage.py shell
>>> import sys
>>> print(sys.path)
>>> exit()
```

### Issue 4: "relation 'django_cache_table' does not exist"

**Problem:** Cache table not created

**Solution:**
```bash
python manage.py createcachetable
```

### Issue 5: Boss chat says "Calendar not connected"

**Problem:** Google Calendar not connected

**Solution:**
1. Get OAuth URL: `GET /api/v1/services/calendar/google/connect/`
2. Visit URL in browser
3. Authorize app
4. Verify: Check `ServiceConnection` model

### Issue 6: "column 'messages' does not exist"

**Problem:** Database migration not run

**Solution:**
```bash
python manage.py makemigrations tenancy
python manage.py migrate
```

### Issue 7: LLM API errors

**Problem:** "LLM provider not available"

**Solution:**
1. Check API key is set: `echo $GROQ_API_KEY` (or check `.env`)
2. Verify provider is configured: `LLM_PRIMARY_PROVIDER=groq`
3. Test API key works:
```bash
curl https://api.groq.com/openai/v1/models \
  -H "Authorization: Bearer $GROQ_API_KEY"
```

---

## Quick Setup Checklist

Before testing, ensure:

- [ ] Virtual environment activated
- [ ] Database migrations run (`python manage.py migrate`)
- [ ] Cache table created (`python manage.py createcachetable`)
- [ ] `.env` file configured with all required variables
- [ ] `FIELD_ENCRYPTION_KEY` generated and set
- [ ] LLM API key set (Groq or OpenAI)
- [ ] At least one tenant created
- [ ] Development server running (`python manage.py runserver`)
- [ ] Google Calendar connected (optional, for boss chat)

---

## Next Steps

After successful testing:

1. **Monitor logs** - Check for any errors or warnings
2. **Test edge cases** - Empty messages, long messages, special characters
3. **Test conversation continuity** - Multiple messages in same conversation
4. **Test rate limiting** - Ensure it works correctly
5. **Update frontend** - Migrate to new endpoints
6. **Deploy to staging** - Test in staging environment

---

## Getting Help

If you encounter issues:

1. **Check logs**: Look at terminal output for errors
2. **Check database**: Verify data is being saved correctly
3. **Check configuration**: Run `ConfigurationValidator`
4. **Review documentation**: See `RESTRUCTURING_COMPLETE.md`
5. **Test components individually**: Run test scripts for each phase

---

**You're now ready to test the new architecture!** 🚀

