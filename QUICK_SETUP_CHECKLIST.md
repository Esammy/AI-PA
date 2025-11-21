# Quick Setup Checklist ✅

Before testing the new endpoints, complete these steps:

## 1. Database Setup

```bash
cd ai_assistant
.venv\Scripts\activate
python manage.py makemigrations tenancy
python manage.py migrate
python manage.py createcachetable
```

## 2. Environment Variables

Check your `.env` file has these:

```bash
# Required
DJANGO_SECRET_KEY=<your-key>
DATABASE_URL=postgresql://...
SUPABASE_URL=https://...
SUPABASE_ANON_KEY=<key>
SUPABASE_SERVICE_ROLE_KEY=<key>
LLM_PRIMARY_PROVIDER=groq
GROQ_API_KEY=<your-groq-key>
FIELD_ENCRYPTION_KEY=<generate-this>

# Optional (for calendar)
GOOGLE_OAUTH_CLIENT_ID=<id>
GOOGLE_OAUTH_CLIENT_SECRET=<secret>
GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8000/api/v1/services/calendar/google/callback/
```

### Generate Encryption Key

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## 3. Create Test Tenant

```bash
python manage.py shell
```

```python
from tenancy.models import Tenant
tenant = Tenant.objects.create(name="Test Company", slug="test-company", is_active=True)
print(f"Tenant External ID: {tenant.external_id}")  # SAVE THIS!
exit()
```

## 4. Start Server

```bash
python manage.py runserver
```

## 5. Test Endpoints

### Public Chat
```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-external-id>" \
  -d '{"message": "I want to book a meeting"}'
```

### Boss Chat
```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/boss/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <your-tenant-external-id>" \
  -d '{"message": "How many meetings do I have today?"}'
```

## 6. Connect Calendar (Optional)

For boss chat to show real meetings:

```bash
# Get OAuth URL
curl -X GET "http://localhost:8000/api/v1/services/calendar/google/connect/" \
  -H "X-Tenant-ID: <your-tenant-external-id>"

# Visit the URL in browser and authorize
```

---

## Troubleshooting Quick Fixes

### "Tenant not found"
- Use `external_id`, not `id`
- Check tenant exists: `Tenant.objects.all()`

### "FIELD_ENCRYPTION_KEY required"
- Generate key (see step 2)
- Add to `.env`
- Restart server

### "column 'messages' does not exist"
- Run migrations: `python manage.py migrate`

### "django_cache_table does not exist"
- Create table: `python manage.py createcachetable`

### "Calendar not connected" (boss chat)
- Connect calendar (see step 6)
- Or test without calendar (will show message)

---

## Expected Results

### Public Chat Response
```json
{
  "success": true,
  "intent": "booking_request",
  "agent": "public_chat_agent",
  "response": "I'd be happy to help...",
  "conversation_id": "uuid"
}
```

### Boss Chat Response (with calendar)
```json
{
  "success": true,
  "intent": "query_calendar",
  "agent": "boss_chat_agent",
  "response": "You have 3 meetings today: ...",
  "tool_results": {"calendar_list_today": {...}}
}
```

### Boss Chat Response (without calendar)
```json
{
  "success": true,
  "response": "I'd love to check your calendar, but it looks like Google Calendar isn't connected yet."
}
```

---

## That's It! 🎉

You're ready to test the new architecture!

For detailed troubleshooting, see `SETUP_AND_TESTING_GUIDE.md`

