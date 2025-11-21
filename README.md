# AI Personal Assistant Platform (AI-PA)

A multi-tenant Django-based AI Personal Assistant Platform for intelligent meeting scheduling and calendar management.

## 🏗️ Architecture

### Current Architecture (Coordinator-Based)

The system uses a **modular, coordinator-based architecture** with specialized agents:

```
Request → Coordinator → Specialized Agent → Tools → Response
```

#### Key Components

1. **Coordinators** (`agents/coordinators/`)
   - `PublicCoordinator`: Routes public/visitor requests to PublicChatAgent
   - `BossCoordinator`: Routes internal/boss requests to BossChatAgent
   - Handles intent classification and agent selection

2. **Specialized Agents** (`agents/`)
   - `PublicChatAgent`: Handles visitor booking requests (constrained access)
   - `BossChatAgent`: Handles boss queries (full calendar access)
   - `CalendarAgent`: Google Calendar integration
   - `EmailAgent`: Email notifications

3. **Tools** (`tools/`)
   - `CalendarTool`: Calendar operations (book, check availability, list events)
   - `EmailTool`: Email sending and confirmations
   - `WhatsAppTool`: WhatsApp notifications (planned)

### API Endpoints

- **Public Chat**: `POST /api/v1/agents/chat/public/`
  - For visitors booking meetings
  - Rate-limited (30 req/min per IP)
  - Constrained calendar access

- **Boss Chat**: `POST /api/v1/agents/chat/boss/`
  - For internal boss queries
  - Full calendar access
  - No rate limiting

- **Status**: `GET /api/v1/agents/status/`
  - System health and execution history

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL with pgvector extension
- Redis (for caching and rate limiting)
- Google OAuth2 credentials (for Calendar/Gmail)
- Supabase account (for auth)

### Installation

1. **Clone and setup**
```bash
cd ai_assistant
pip install -r requirements.txt
```

2. **Configure environment** (`.env`)
```env
# Database
DATABASE_URL=postgresql://user:pass@localhost:5432/ai_pa

# Supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-anon-key
SUPABASE_SERVICE_KEY=your-service-key

# LLM Providers
GROQ_API_KEY=your-groq-key
OPENAI_API_KEY=your-openai-key

# Google OAuth2
GOOGLE_CLIENT_ID=your-client-id
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://localhost:8000/api/v1/services/oauth/callback/

# Encryption
FIELD_ENCRYPTION_KEY=your-32-byte-key
```

3. **Run migrations**
```bash
python manage.py migrate
```

4. **Create tenant**
```bash
python manage.py shell
from tenancy.models import Tenant
tenant = Tenant.objects.create(
    name="Your Company",
    external_id="your-supabase-org-id",
    timezone="America/New_York"
)
```

5. **Connect Google Calendar**
- Visit: `http://localhost:8000/api/v1/services/oauth/authorize/?tenant_id=<tenant-id>`
- Complete OAuth flow
- Calendar will be automatically connected

6. **Start server**
```bash
python manage.py runserver
```

## 📚 Usage Examples

### Public Chat (Booking)

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: your-tenant-id" \
  -d '{
    "message": "I want to book a meeting tomorrow at 2pm. My name is John Doe, email john@example.com. Purpose: Discuss project proposal."
  }'
```

### Boss Chat (Query)

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/boss/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: your-tenant-id" \
  -d '{
    "message": "How many meetings do I have today?"
  }'
```

## 🔧 Configuration

### Agent Configuration

Customize agent behavior via `AgentConfig` model:

```python
from tenancy.models import AgentConfig

config = AgentConfig.objects.create(
    tenant=tenant,
    persona_name="Alex",
    tone="friendly",
    language_style="casual",
    custom_instructions="Always confirm meeting details twice"
)
```

### Capability Policies

Control tool access per role via `CapabilityPolicy`:

```python
from tenancy.models import CapabilityPolicy, ROLE_PUBLIC_ASSISTANT

policy = CapabilityPolicy.objects.create(
    tenant=tenant,
    agent_role=ROLE_PUBLIC_ASSISTANT,
    allowed_tools=["calendar.book_event", "calendar.check_availability"],
    max_tokens=2000,
    temperature=0.7
)
```

## 🧪 Testing

```bash
# Run all tests
python manage.py test

# Test specific module
python manage.py test agents.tests
python manage.py test tenancy.tests
```

## 📁 Project Structure

```
ai_assistant/
├── agents/                    # Agent implementations
│   ├── coordinators/         # Request coordinators
│   ├── base_agent.py         # Base agent class
│   ├── public_chat_agent.py  # Public chat handler
│   ├── boss_chat_agent.py    # Boss chat handler
│   ├── calendar_agent.py     # Calendar operations
│   ├── email_agent.py        # Email operations
│   └── views.py              # API endpoints
├── tools/                     # Tool implementations
│   ├── calendar_tool.py      # Calendar tool
│   ├── email_tool.py         # Email tool
│   └── whatsapp_tool.py      # WhatsApp tool
├── tenancy/                   # Multi-tenancy & models
│   ├── models.py             # Core data models
│   ├── middleware.py         # Tenant resolution
│   └── views.py              # Tenant management
├── llm/                       # LLM provider abstraction
│   ├── base.py               # Base LLM interface
│   ├── providers.py          # Provider implementations
│   └── factory.py            # Provider factory
├── services/                  # External services
│   ├── google_oauth.py       # Google OAuth2
│   └── notifications.py      # Notification services
├── core/                      # Core utilities
│   ├── authentication.py     # Supabase auth
│   ├── timezone_utils.py     # Timezone handling
│   └── validation.py         # Input validation
└── ai_assistant/             # Django settings
    └── settings.py
```

## 🔐 Security

- **Multi-tenancy**: Complete data isolation per tenant
- **Encrypted Credentials**: OAuth tokens encrypted at rest
- **Rate Limiting**: Public endpoints rate-limited
- **Role-Based Access**: Tools restricted by agent role
- **JWT Authentication**: Supabase JWT for auth (planned)

## 🛠️ Development

### Adding a New Tool

1. Create tool class in `tools/`:
```python
from tools.base_tool import BaseTool

class MyTool(BaseTool):
    ACCESS_LEVEL = BaseTool.ACCESS_BOSS  # or ACCESS_PUBLIC
    
    def execute(self, **kwargs):
        # Tool logic
        return {"success": True, "result": "..."}
```

2. Register in agent:
```python
# In BossChatAgent or PublicChatAgent
self.tools["my_tool"] = MyTool(tenant=self.tenant)
```

### Adding a New Agent

1. Create agent in `agents/`:
```python
from agents.base_agent import BaseAgent

class MyAgent(BaseAgent):
    def execute(self, input_data, context=None):
        # Agent logic
        return {"success": True, "response": "..."}
```

2. Register in `AgentFactory`:
```python
_agent_classes = {
    "my_agent": MyAgent,
    # ...
}
```

## 📊 Monitoring

- **Agent Executions**: Logged in `AgentExecution` model
- **LLM Usage**: Tracked in `LLMUsage` model
- **Webhook Logs**: Stored in `WebhookLog` model

Query via Django admin or API:
```python
from tenancy.models import AgentExecution, LLMUsage

# Recent executions
executions = AgentExecution.objects.for_tenant(tenant).order_by('-created_at')[:10]

# LLM costs
usage = LLMUsage.objects.for_tenant(tenant).aggregate(
    total_cost=Sum('cost_usd')
)
```

## 🐛 Troubleshooting

### Calendar Events Not Showing

1. Check OAuth connection:
```python
from tenancy.models import ServiceConnection
conn = ServiceConnection.objects.for_tenant(tenant).get(service_type='google_calendar')
print(conn.is_active)
```

2. Verify calendar permissions in Google Cloud Console

### Rate Limiting Issues

Adjust limits in `agents/views.py`:
```python
limit = 30  # requests per minute
```

### Timezone Issues

Ensure tenant timezone is set:
```python
tenant.timezone = "America/New_York"
tenant.save()
```

## 📝 License

Proprietary - All rights reserved

## 🤝 Support

For issues or questions, contact the development team.

