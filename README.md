# AI-PA

Multi-tenant AI personal assistant backend built with Django. Each tenant (company) gets:

- a **boss assistant** (LangGraph multi-agent chat) that manages the owner's calendar, email and tasks, including over WhatsApp;
- a **public assistant** on the tenant's subdomain that lets visitors book meetings;
- **meeting transcription** (AssemblyAI streaming over WebSockets) with LLM-generated minutes;
- Google Calendar/Gmail and Microsoft Outlook integrations, scheduled notifications and a dashboard API.

Authentication is handled by **Supabase** (JWT); all business data lives in **PostgreSQL** via the Django ORM.

## Stack

- Python 3, Django 5.2, Django REST Framework, Django Channels (Daphne)
- PostgreSQL, Redis (cache, Celery broker, Channels layer in production)
- Celery for background jobs
- LangChain / LangGraph with Groq (default), OpenAI or Mistral

## Project layout

| Path | Purpose |
| --- | --- |
| `ai_assistant/` | Settings, URLs, ASGI/WSGI and Celery app |
| `core/` | Supabase JWT auth, middleware, config validation, health checks, management commands |
| `auth_accounts/` | Sign up / sign in / OTP / user endpoints |
| `tenancy/` | Tenants, members, agent config, tasks, tenant middleware and permissions |
| `agents/` | Boss and public chat agents, LangGraph workflow, WebSocket consumers |
| `tools/` | Calendar, email and WhatsApp tools used by the agents |
| `llm/` | LLM provider abstraction with fallback between providers |
| `services/` | OAuth (Google/Outlook), notifications, WhatsApp webhook, scheduling services |
| `meeting_transcription/` | Meeting transcription WebSocket, meetings API, minutes generation |
| `dashboard/`, `marketing/` | Dashboard API and marketing pages |

## Local setup

1. **Prerequisites:** Python, PostgreSQL and Redis running locally, plus a Supabase project.

2. **Install dependencies**

   ```bash
   python -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. **Create a database** (example):

   ```sql
   CREATE DATABASE aipa_db;
   ```

4. **Configure environment:** copy `.env.example` to `.env` and fill it in. The app refuses to start unless these are set:

   - `DJANGO_SECRET_KEY` (at least 50 characters), `DJANGO_DEBUG`
   - `DATABASE_URL` (PostgreSQL)
   - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`
   - at least one of `GROQ_API_KEY`, `OPENAI_API_KEY`, `MISTRAL_API_KEY`
   - `FIELD_ENCRYPTION_KEY` (required when `DJANGO_DEBUG=False`; encrypts stored OAuth tokens)

   Generate keys with:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(50))"                                  # DJANGO_SECRET_KEY
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"     # FIELD_ENCRYPTION_KEY
   ```

   See `.env.example` for optional integrations (Google/Outlook OAuth, Twilio WhatsApp, AssemblyAI, SMTP).

5. **Migrate and run**

   ```bash
   python manage.py migrate
   daphne -p 8000 ai_assistant.asgi:application   # HTTP + WebSockets (chat streaming, transcription)
   celery -A ai_assistant worker -l info          # background jobs (reminders, notifications)
   ```

   `python manage.py runserver` also works for the HTTP API, but it does not serve the WebSocket endpoints.

## Useful URLs

- `GET /health/`: health check
- `/api/docs/`: Swagger UI, `/api/redoc/`: ReDoc, `/api/schema/`: OpenAPI schema
- `/api/v1/...`: REST API (auth, agents, tenancy, services, dashboard, minutes)

## Management commands

```bash
python manage.py send_due_notifications     # send scheduled notifications (run periodically)
python manage.py migrate_supabase_users     # create Django users for Supabase-linked tenant users (--dry-run to preview)
python manage.py cleanup_test_data          # remove test users/tenants (preview by default; --confirm to delete)
```

## Tests

Tests need the PostgreSQL database configured in `.env`:

```bash
pytest
```

## Deployment notes

- Set `DJANGO_DEBUG=False`, a strong `DJANGO_SECRET_KEY` and `FIELD_ENCRYPTION_KEY`.
- Behind a reverse proxy / load balancer, set `TRUSTED_PROXY_COUNT` (e.g. `1`) so client IPs and HTTPS are detected correctly (rate limiting, Twilio signature validation).
- Set `REDIS_URL` so cache, Celery and the Channels layer share Redis.
- Set `VERCEL_DOMAIN` / `VERCEL_PROJECT_NAME` for the frontend's CORS origins.
