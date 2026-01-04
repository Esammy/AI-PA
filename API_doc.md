# AI-PA Backend API Documentation

Complete API reference for the AI Personal Assistant backend.

**Base URL**: `https://yourplatform.com` or `http://localhost:8000` (development)

**API Version**: v1

**Authentication**: Most endpoints require JWT authentication via Supabase. Include the token in the `Authorization` header:
```
Authorization: Bearer <access_token>
```

**Multi-Tenant Support**: The system supports multi-tenant architecture where each tenant has a subdomain (e.g., `tenant.yourplatform.com`). Tenant context is automatically resolved from:
- Subdomain in the request hostname
- `X-Tenant-Subdomain` header
- JWT token claims (`tenant_id`)

---

## Table of Contents

1. [Authentication](#authentication)
2. [Tenancy](#tenancy)
3. [Agents & Chat](#agents--chat)
4. [Services & Integrations](#services--integrations)
5. [Agent Configuration](#agent-configuration)
6. [Meeting Minutes](#meeting-minutes)
7. [LLM](#llm)
8. [Core](#core)

---

## Authentication

### Check Authentication Status

**GET** `/api/v1/auth-status/`

Public endpoint to check current authentication status.

**Authentication**: Not required

**Response**:
```json
{
  "auth": true,
  "user": {
    "id": "uuid",
    "email": "user@example.com",
    "full_name": "John Doe",
    "tenant_id": "tenant-uuid",
    "tenant_slug": "johndoe",
    "tenant_name": "John's Company"
  },
  "tenant": {
    "id": "tenant-uuid",
    "slug": "johndoe",
    "name": "John's Company"
  }
}
```

---

### Sign Up

**POST** `/api/v1/auth/signup/`

Create a new user account and tenant.

**Authentication**: Not required

**Request Body**:
```json
{
  "email": "user@example.com",
  "password": "securepassword123",
  "full_name": "John Doe",
  "company_name": "John's Company",
  "desired_slug": "johndoe",
  "metadata": {}
}
```

**Response** (201 Created):
```json
{
  "user": {
    "id": "uuid",
    "email": "user@example.com",
    ...
  },
  "session": {
    "access_token": "jwt_token",
    "refresh_token": "refresh_token",
    ...
  },
  "tenant_id": "tenant-uuid",
  "tenant_slug": "johndoe",
  "booking_url": "https://johndoe.yourplatform.com/",
  "boss_url": "https://johndoe.yourplatform.com/boss/"
}
```

**Note**: If email confirmation is required, `session` will be `null`.

---

### Sign In

**POST** `/api/v1/auth/signin/`

Authenticate user and get access tokens.

**Authentication**: Not required

**Request Body**:
```json
{
  "email": "user@example.com",
  "password": "securepassword123"
}
```

**Response** (200 OK):
```json
{
  "user": {
    "id": "uuid",
    "email": "user@example.com",
    ...
  },
  "session": {
    "access_token": "jwt_token",
    "refresh_token": "refresh_token",
    "expires_in": 3600,
    ...
  },
  "tenant_id": "tenant-uuid",
  "tenant_slug": "johndoe"
}
```

---

### Sign Out

**POST** `/api/v1/auth/signout/`

Sign out the current user.

**Authentication**: Required

**Request Body**:
```json
{
  "refresh_token": "refresh_token"  // Optional
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "message": "Signed out successfully"
}
```

---

### Refresh Session

**POST** `/api/v1/auth/refresh/`

Refresh access token using refresh token.

**Authentication**: Not required (uses refresh token)

**Request Body**:
```json
{
  "refresh_token": "refresh_token"
}
```

**Response** (200 OK):
```json
{
  "access_token": "new_jwt_token",
  "refresh_token": "new_refresh_token",
  "expires_in": 3600
}
```

---

### Get Current User

**GET** `/api/v1/auth/user/`

Get current authenticated user information.

**Authentication**: Required

**Response** (200 OK):
```json
{
  "id": "uuid",
  "email": "user@example.com",
  "full_name": "John Doe",
  "metadata": {},
  "tenant_id": "tenant-uuid",
  "tenant_slug": "johndoe"
}
```

---

### Reset Password

**POST** `/api/v1/auth/reset-password/`

Request password reset email.

**Authentication**: Not required

**Request Body**:
```json
{
  "email": "user@example.com"
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "message": "Password reset email sent"
}
```

---

### Verify OTP

**POST** `/api/v1/auth/verify-otp/`

Verify OTP token for password reset or email confirmation.

**Authentication**: Not required

**Request Body**:
```json
{
  "email": "user@example.com",
  "token": "otp_token",
  "type": "recovery"  // or "signup"
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "message": "OTP verified successfully"
}
```

---

## Tenancy

### Check Slug Availability

**GET** `/api/v1/check-slug/`

Check if a tenant slug/subdomain is available.

**Authentication**: Not required

**Query Parameters**:
- `slug` (required): Desired slug to check

**Response** (200 OK):
```json
{
  "slug": "johndoe",
  "available": true,
  "domain": "yourplatform.com",
  "message": "This subdomain is available."
}
```

**If unavailable**:
```json
{
  "slug": "johndoe",
  "available": false,
  "domain": "yourplatform.com",
  "message": "This subdomain is already taken.",
  "suggestions": ["johndoe-2", "johndoe-3"]
}
```

**Rate Limiting**: Throttled to prevent abuse

---

### Get Tenant Timezone

**GET** `/api/v1/timezone/`

Get tenant's timezone setting.

**Authentication**: Required

**Response** (200 OK):
```json
{
  "timezone": "America/New_York",
  "tenant_id": "tenant-uuid"
}
```

---

## Agents & Chat

### Public Chat

**POST** `/api/v1/agents/chat/public/` or `/api/chat/public/`

Public chat endpoint for booking meetings. Uses constrained assistant with limited capabilities.

**Authentication**: Not required (but tenant context required via subdomain or header)

**Headers**:
- `X-Tenant-Subdomain`: Tenant slug (if not using subdomain)

**Request Body**:
```json
{
  "message": "Can I book a meeting next Tuesday at 2pm?",
  "conversation_id": "optional-uuid"  // Optional: for continuing conversations
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "request_id": "uuid",
  "intent": "book_meeting",
  "agent": "public_chat_agent",
  "response": "I'd be happy to help you book a meeting...",
  "conversation_id": "uuid",
  "needs_more_info": false,
  "agent_results": {}
}
```

**Rate Limiting**: 30 requests per minute per tenant + IP

**Note**: This endpoint is CSRF-exempt for public access.

---

### Boss Chat

**POST** `/api/v1/agents/chat/boss/` or `/api/chat/boss/`

Boss chat endpoint with full capabilities. Can access calendar, email, and other tools.

**Authentication**: Required (Tenant Owner)

**Request Body**:
```json
{
  "message": "What meetings do I have tomorrow?",
  "conversation_id": "optional-uuid"
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "request_id": "uuid",
  "intent": "check_calendar",
  "agent": "boss_chat_agent",
  "response": "You have 3 meetings tomorrow...",
  "conversation_id": "uuid",
  "needs_more_info": false,
  "agent_results": {
    "tool_calls": [...]
  }
}
```

---

### Orchestrator Status

**GET** `/api/v1/agents/status/`

Get orchestrator and agent status.

**Authentication**: Required

**Response** (200 OK):
```json
{
  "status": "operational",
  "agents": {
    "public_chat_agent": "active",
    "boss_chat_agent": "active"
  },
  "version": "1.0.0"
}
```

---

## Services & Integrations

### Get Service Status

**GET** `/api/v1/services/status/`

Get status of all service connections (Google Calendar, Gmail, etc.).

**Authentication**: Required

**Response** (200 OK):
```json
{
  "calendar": {
    "google": {
      "connected": true,
      "provider": "google",
      "account_email": "user@gmail.com",
      "calendar_id": "primary",
      "connected_at": "2024-01-01T00:00:00Z",
      "is_expired": false,
      "needs_refresh": false
    }
  },
  "email": {
    "google": {
      "connected": true,
      "provider": "google",
      "account_email": "user@gmail.com",
      "connected_at": "2024-01-01T00:00:00Z",
      "is_expired": false,
      "needs_refresh": false
    }
  }
}
```

---

### Connect Google Calendar

**GET** `/api/v1/services/calendar/google/connect/`

Start Google Calendar OAuth flow.

**Authentication**: Required

**Query Parameters**:
- `redirect_url` (optional): URL to redirect after OAuth

**Response** (302 Redirect):
Redirects to Google OAuth consent screen.

---

### Google Calendar OAuth Callback

**GET** `/api/v1/services/calendar/google/callback/`

OAuth callback endpoint (handled automatically by Google).

**Authentication**: Not required (handled via OAuth state)

**Query Parameters**:
- `code`: OAuth authorization code
- `state`: Signed OAuth state token

**Response** (302 Redirect):
Redirects to frontend callback URL or settings page.

---

### Disconnect Service

**POST** `/api/v1/services/disconnect/`

Disconnect a service connection.

**Authentication**: Required

**Request Body**:
```json
{
  "service_type": "google_calendar",  // or "google_email"
  "provider": "google"
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "message": "Service disconnected successfully"
}
```

---

### OAuth Config Check

**GET** `/api/v1/services/oauth-config-check/`

Check if OAuth is properly configured.

**Authentication**: Required

**Response** (200 OK):
```json
{
  "configured": true,
  "google": {
    "client_id": "configured",
    "client_secret": "configured",
    "redirect_uri": "configured"
  }
}
```

---

### Get Preferences

**GET** `/api/v1/services/preferences/`

Get tenant preferences (work schedule, meeting preferences, etc.).

**Authentication**: Required

**Response** (200 OK):
```json
{
  "work_start_time": "09:00",
  "work_end_time": "17:00",
  "work_days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
  "min_meeting_duration": 30,
  "max_meeting_duration": 120,
  "buffer_time_minutes": 15,
  "max_meetings_per_day": null,
  "focus_time_blocks": [],
  "deep_work_duration": 120,
  "reminder_lead_time": 30,
  "daily_summary_time": null,
  "weekly_planning_day": "sunday",
  "energy_pattern": {},
  "preferred_meeting_times": {},
  "no_meeting_days": [],
  "lunch_time_start": "12:00",
  "lunch_time_end": "13:00",
  "proactivity_level": "medium",
  "communication_style": "professional"
}
```

---

### Update Preferences

**POST** `/api/v1/services/preferences/`

Update tenant preferences.

**Authentication**: Required

**Request Body** (all fields optional):
```json
{
  "work_start_time": "09:00",
  "work_end_time": "17:00",
  "work_days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
  "min_meeting_duration": 30,
  "max_meeting_duration": 120,
  "buffer_time_minutes": 15,
  "max_meetings_per_day": 8,
  "proactivity_level": "high",
  "communication_style": "professional"
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "message": "Preferences updated successfully"
}
```

---

### Learn Preferences from History

**POST** `/api/v1/services/preferences/learn-from-history/`

Analyze calendar history to learn user preferences.

**Authentication**: Required

**Request Body**:
```json
{
  "days_back": 90  // Optional: number of days to analyze (default: 90)
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "learned_preferences": {
    "preferred_meeting_times": {
      "09": 5,
      "10": 8,
      "14": 6
    },
    "energy_pattern": {
      "morning": "high",
      "afternoon": "medium"
    }
  }
}
```

---

### Get Preference Suggestions

**GET** `/api/v1/services/preferences/suggestions/`

Get AI-generated preference suggestions based on usage patterns.

**Authentication**: Required

**Response** (200 OK):
```json
{
  "suggestions": [
    {
      "type": "work_hours",
      "recommendation": "Consider starting at 8:00 AM based on your meeting patterns",
      "confidence": 0.85
    }
  ]
}
```

---

### Send Due Notifications

**POST** `/api/v1/services/notifications/send-due/`

Manually trigger sending of due notifications.

**Authentication**: Required

**Response** (200 OK):
```json
{
  "success": true,
  "notifications_sent": 3
}
```

---

### Schedule Daily Summary

**POST** `/api/v1/services/notifications/daily-summary/`

Schedule or update daily summary notification time.

**Authentication**: Required

**Request Body**:
```json
{
  "time": "18:00"  // Time in HH:MM format
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "scheduled_time": "18:00"
}
```

---

### Auto Block Focus Time

**POST** `/api/v1/services/focus-time/auto-block/`

Automatically block focus time based on preferences.

**Authentication**: Required

**Request Body**:
```json
{
  "duration_minutes": 120,
  "start_time": "14:00"  // Optional
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "blocked_events": [
    {
      "id": "event-uuid",
      "start": "2024-01-01T14:00:00Z",
      "end": "2024-01-01T16:00:00Z"
    }
  ]
}
```

---

### Suggest Optimal Times

**POST** `/api/v1/services/optimal-times/`

Get AI-suggested optimal meeting times.

**Authentication**: Required

**Request Body**:
```json
{
  "duration_minutes": 60,
  "date": "2024-01-15",  // Optional: specific date
  "preferences": {}  // Optional: override preferences
}
```

**Response** (200 OK):
```json
{
  "suggestions": [
    {
      "start": "2024-01-15T09:00:00Z",
      "end": "2024-01-15T10:00:00Z",
      "score": 0.95,
      "reason": "High energy period, no conflicts"
    }
  ]
}
```

---

### Schedule Wellness Reminders

**POST** `/api/v1/services/wellness/reminders/`

Schedule wellness reminders based on meeting patterns.

**Authentication**: Required

**Request Body**:
```json
{
  "enabled": true,
  "reminder_types": ["break", "hydration", "stretch"]
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "scheduled_reminders": 5
}
```

---

## Agent Configuration

### Get Agent Config

**GET** `/api/v1/agent-config/`

Get agent configuration for the tenant.

**Authentication**: Required

**Response** (200 OK):
```json
{
  "id": "uuid",
  "tenant_id": "tenant-uuid",
  "tenant_name": "John's Company",
  "persona_name": "Alex",
  "persona_description": "Professional and friendly assistant",
  "tone": "professional",
  "language_style": "clear",
  "greeting_message": "Hello! How can I help you today?",
  "response_style": {
    "use_emojis": false,
    "formality_level": "professional"
  },
  "custom_instructions": "Always be concise and helpful",
  "chat_agent_config": {},
  "calendar_agent_config": {},
  "email_agent_config": {},
  "is_active": true,
  "metadata": {}
}
```

---

### Create Agent Config

**POST** `/api/v1/agent-config/`

Create agent configuration for the tenant.

**Authentication**: Required

**Request Body**:
```json
{
  "persona_name": "Alex",
  "persona_description": "Professional assistant",
  "tone": "professional",
  "language_style": "clear",
  "greeting_message": "Hello!",
  "custom_instructions": "Be helpful and concise"
}
```

**Response** (201 Created):
```json
{
  "id": "uuid",
  ...
}
```

---

### Update Agent Config

**PATCH** `/api/v1/agent-config/update/` or **PUT** `/api/v1/agent-config/update/`

Update agent configuration.

**Authentication**: Required

**Request Body** (all fields optional):
```json
{
  "persona_name": "Sarah",
  "tone": "friendly",
  "custom_instructions": "Updated instructions"
}
```

**Response** (200 OK):
```json
{
  "id": "uuid",
  ...
}
```

---

### Get Agent Config by Role

**GET** `/api/v1/agent-config/<agent_role>/`

Get agent configuration for a specific role.

**Authentication**: Required

**Path Parameters**:
- `agent_role`: `boss_assistant` or `public_assistant`

**Response** (200 OK):
```json
{
  "id": "uuid",
  "agent_role": "boss_assistant",
  "persona_name": "Alex",
  ...
}
```

---

### Preview Agent Config

**POST** `/api/v1/agent-config/preview/`

Preview how agent config will affect responses without saving.

**Authentication**: Required

**Request Body**:
```json
{
  "persona_name": "Alex",
  "tone": "professional",
  "custom_instructions": "Be helpful",
  "test_message": "Hello, can you help me?"
}
```

**Response** (200 OK):
```json
{
  "preview_response": "Hello! I'd be happy to help you...",
  "config_applied": true
}
```

---

### Get Capability Policy

**GET** `/api/v1/agents/policy/<agent_role>/`

Get capability and redaction policy for an agent role.

**Authentication**: Required

**Path Parameters**:
- `agent_role`: `boss_assistant` or `public_assistant`

**Response** (200 OK):
```json
{
  "agent_role": "public_assistant",
  "allowed_tools": [
    "calendar.freeBusy.read",
    "calendar.events.create"
  ],
  "redaction_rules": {
    "strip_internal_emails": true,
    "drop_fields": ["internal_notes"]
  },
  "context_max_tokens": 2048,
  "llm_temperature_override": null
}
```

---

## Meeting Minutes

### Start Recording

**POST** `/api/v1/minutes/recordings/start/`

Start a new meeting recording session.

**Authentication**: Required (Tenant Owner)

**Request Body**:
```json
{
  "calendar_event_id": "optional-uuid"  // Optional: link to calendar event
}
```

**Response** (201 Created):
```json
{
  "success": true,
  "recording_id": "uuid",
  "status": "recording",
  "started_at": "2024-01-01T10:00:00Z"
}
```

---

### Stop Recording

**POST** `/api/v1/minutes/recordings/stop/`

Stop an active recording session.

**Authentication**: Required (Tenant Owner)

**Request Body**:
```json
{
  "recording_id": "uuid"
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "recording_id": "uuid",
  "status": "processing",
  "stopped_at": "2024-01-01T11:00:00Z"
}
```

---

### Get Recording Status

**GET** `/api/v1/minutes/recordings/status/`

Get recording and processing status.

**Authentication**: Required (Tenant Owner)

**Query Parameters**:
- `recording_id` (required): Recording UUID

**Response** (200 OK):
```json
{
  "recording_id": "uuid",
  "status": "completed",  // recording, processing, completed, failed
  "started_at": "2024-01-01T10:00:00Z",
  "stopped_at": "2024-01-01T11:00:00Z",
  "transcription_status": "completed",
  "minutes_status": "completed",
  "progress": 100
}
```

---

### Upload Audio

**POST** `/api/v1/minutes/recordings/<recording_id>/upload/`

Upload audio chunks for streaming upload.

**Authentication**: Required (Tenant Owner)

**Request Body** (multipart/form-data):
- `audio`: Audio file
- `chunk_number`: Chunk sequence number (optional)

**Response** (200 OK):
```json
{
  "success": true,
  "chunk_received": true,
  "total_chunks": 5
}
```

---

### List Minutes

**GET** `/api/v1/minutes/minutes/`

List all meeting minutes for the tenant.

**Authentication**: Required (Tenant Owner)

**Query Parameters**:
- `limit` (optional): Number of results (default: 20)
- `offset` (optional): Pagination offset

**Response** (200 OK):
```json
{
  "count": 10,
  "results": [
    {
      "id": "uuid",
      "recording_id": "uuid",
      "title": "Weekly Team Meeting",
      "date": "2024-01-01T10:00:00Z",
      "duration_minutes": 60,
      "status": "completed",
      "summary": "Meeting summary..."
    }
  ]
}
```

---

### Download Transcription

**GET** `/api/v1/minutes/minutes/<recording_id>/transcription/`

Download transcription for a recording.

**Authentication**: Required (Tenant Owner)

**Path Parameters**:
- `recording_id`: Recording UUID

**Response** (200 OK):
Returns transcription text file or JSON:
```json
{
  "transcription": "Full transcription text...",
  "segments": [...]
}
```

---

### Download Minutes

**GET** `/api/v1/minutes/minutes/<minutes_id>/download/`

Download formatted meeting minutes.

**Authentication**: Required (Tenant Owner)

**Path Parameters**:
- `minutes_id`: Minutes UUID

**Query Parameters**:
- `format` (optional): `pdf`, `docx`, `txt` (default: `pdf`)

**Response** (200 OK):
Returns file download (PDF, DOCX, or TXT).

---

## LLM

### Test LLM

**POST** `/api/v1/llm/test/`

Test LLM provider with a prompt.

**Authentication**: Required

**Request Body**:
```json
{
  "prompt": "What is the capital of France?",
  "system_prompt": "You are a helpful assistant",  // Optional
  "provider": "groq",  // Optional: groq, openai, mistral
  "temperature": 0.7  // Optional
}
```

**Response** (200 OK):
```json
{
  "success": true,
  "response": "The capital of France is Paris.",
  "provider": "groq",
  "model": "llama-3.1-70b-versatile",
  "tokens": {
    "prompt": 10,
    "completion": 5,
    "total": 15
  },
  "cost": "$0.000012",
  "finish_reason": "stop"
}
```

---

### Get LLM Providers Status

**GET** `/api/v1/llm/providers/`

Get status of all LLM providers.

**Authentication**: Required

**Response** (200 OK):
```json
{
  "providers": {
    "groq": {
      "available": true,
      "models": ["llama-3.1-70b-versatile", ...]
    },
    "openai": {
      "available": true,
      "models": ["gpt-4", "gpt-3.5-turbo", ...]
    }
  }
}
```

---

## Core

### Auth Status

**GET** `/api/v1/auth-status/`

See [Check Authentication Status](#check-authentication-status) above.

---

## Error Responses

All endpoints may return the following error responses:

### 400 Bad Request
```json
{
  "error": "Validation error message",
  "details": {...}
}
```

### 401 Unauthorized
```json
{
  "error": "Authentication required"
}
```

### 403 Forbidden
```json
{
  "error": "Permission denied"
}
```

### 404 Not Found
```json
{
  "error": "Resource not found"
}
```

### 429 Too Many Requests
```json
{
  "error": "Too many requests. Please slow down."
}
```

### 500 Internal Server Error
```json
{
  "error": "Internal server error",
  "message": "Detailed error message"
}
```

---

## Tenant Subdomain Endpoints

Some endpoints are available with shorter paths on tenant subdomains:

- `/api/chat/public/` → `/api/v1/agents/chat/public/`
- `/api/chat/boss/` → `/api/v1/agents/chat/boss/`

These endpoints work the same way but are accessible via shorter URLs on tenant subdomains (e.g., `johndoe.yourplatform.com/api/chat/public/`).

---

## Rate Limiting

- **Public Chat**: 30 requests per minute per tenant + IP
- **Slug Check**: Throttled (see settings)
- **OAuth Connect**: 10 requests per hour per IP

---

## Notes

1. **Multi-Tenant Architecture**: The system automatically resolves tenant context from subdomain, headers, or JWT claims.

2. **CSRF Protection**: Most endpoints require CSRF tokens except:
   - Public chat endpoints (CSRF-exempt)
   - OAuth callbacks

3. **Authentication**: Use Supabase JWT tokens. Tokens are validated and tenant context is extracted automatically.

4. **Tenant Isolation**: All data is automatically scoped to the tenant. Users can only access data for their tenant.

5. **Web Pages**: Some routes serve HTML pages (e.g., `/login/`, `/signup/`, `/dashboard/`) - these are not API endpoints but web pages.

---

## Version History

- **v1**: Current API version
  - Multi-tenant support
  - Agent orchestration
  - Service integrations
  - Meeting minutes
  - Preference learning

---

**Last Updated**: 2024-01-01



