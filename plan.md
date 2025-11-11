Project Overview
Build an AI Executive Assistant Platform (A.E.A.P.) - a Django-based backend that enables businesses to deploy autonomous AI assistants. The system uses a multi-agent architecture with a hub-and-spoke model where all agents communicate through a central Orchestrator.
Tech Stack

Backend: Django (latest stable version)
AI Framework: LangChain + LangGraph for agent orchestration
Database: Supabase (PostgreSQL with pgvector extension)
Authentication: Supabase Auth
Cache/State: Redis for agent state persistence
Voice: Twilio (outbound calls), OpenAI Whisper (STT), Coqui TTS (TTS - pre-loaded from HuggingFace)
Calendar: Calendly API + Google Workspace API
Email: Django email backend
LLM Providers: Groq (primary), OpenAI, Mistral (all via LangChain wrappers)

Architecture Requirements
Multi-Tenancy

Single schema design with tenant_id column on all relevant tables
Every API request must be scoped to a tenant
Implement tenant isolation middleware

Core Agent System (5 Agents)
1. Ingestion Agent

Receives triggers from multiple channels (webhooks, form submissions, emails)
Converts unstructured input into structured JSON format
Channels to support: Web form webhooks, email (IMAP), Calendly webhooks
Passes structured data to Orchestrator

2. Orchestrator Agent (The Brain)

Central coordinator - all agents report to it (hub-and-spoke pattern)
Receives structured requests from Ingestion Agent
Consults Context Agent for user preferences and history
Creates action plan and delegates tasks to appropriate Action Agents
Tracks execution state in Redis
Handles error recovery and retry logic
Logs all decisions and actions
Built using LangGraph for state management

3. Context Agent (Memory/RAG)

Maintains long-term memory using pgvector in Supabase
Stores: user preferences, past conversations, meeting history, contact information
Provides context to Orchestrator before any action
Implements RAG (Retrieval Augmented Generation) pattern
Vector embeddings stored in pgvector

4. Action Agent Suite (The Hands)
Multiple specialized sub-agents:
a) Outbound Voice Agent (Priority Feature)

Uses Twilio for placing outbound calls
Real-time conversation flow:

Twilio initiates call
OpenAI Whisper (pre-loaded from HuggingFace) for Speech-to-Text
LLM processes transcription and generates response
Coqui TTS (pre-loaded from HuggingFace) for Text-to-Speech
Response sent back to Twilio


Handles: scheduling appointments, answering questions, handling objections
Queries Calendar Agent in real-time during call for availability
Supports streaming responses for natural conversation flow

b) Calendar Agent

Integrates with Calendly API and Google Calendar API
Functions: check availability, create events, send invites, handle rescheduling
Respects user-defined scheduling rules (no meetings before 10am, buffer times, etc.)
Time zone aware

c) Email Agent

Sends confirmation emails, follow-ups, reminders
Uses Django email backend
Template-based email generation

d) Future: CRM Agent (placeholder for later)
5. Reporting Agent

Proactive communication with the boss
Sends updates via: Email, SMS (Twilio)
Daily briefings, meeting reminders, action item summaries
Future: Slack/Teams integration

LLM Provider Abstraction Module
Create a clean switching mechanism:

Abstract base class for LLM providers
Implementations for: Groq, OpenAI, Mistral (via LangChain)
Support for streaming responses
Configuration-based provider selection (environment variables)
Graceful fallback if primary provider fails
Track usage/costs per provider

API Design
RESTful API Endpoints:

Webhook Ingestion

POST /api/v1/webhooks/form-submission - Web form submissions
POST /api/v1/webhooks/calendly - Calendly events
POST /api/v1/webhooks/twilio-voice - Twilio voice callbacks


Agent Management

GET /api/v1/agents/status - Check agent status
POST /api/v1/agents/trigger - Manually trigger agent workflow
GET /api/v1/agents/logs - View agent execution logs


User Preferences

GET /api/v1/preferences - Get user preferences
PUT /api/v1/preferences - Update preferences
POST /api/v1/preferences/scheduling-rules - Set calendar rules


Calendar

GET /api/v1/calendar/availability - Check availability
POST /api/v1/calendar/book - Book appointment
GET /api/v1/calendar/events - List events


Contacts/Leads

POST /api/v1/contacts - Create contact
GET /api/v1/contacts - List contacts
GET /api/v1/contacts/{id}/history - Interaction history



All endpoints must:

Require authentication (Supabase JWT)
Validate tenant_id
Return proper HTTP status codes
Include request/response logging

Database Schema (Supabase/PostgreSQL)
Core Tables:

tenants - Customer accounts
users - Synced with Supabase Auth, linked to tenant
user_preferences - Scheduling rules, voice preferences, work hours
contacts - Lead/client information
conversations - Interaction history with vector embeddings (pgvector)
calendar_events - Scheduled meetings
agent_executions - Audit trail of all agent actions
webhooks_log - Incoming webhook events
llm_usage - Track LLM API calls and costs

Enable pgvector extension for RAG functionality.
Redis State Management

Agent execution state (LangGraph states)
Active call sessions (Twilio call SID → conversation state)
Rate limiting counters
Cache for frequently accessed data (user preferences, calendar availability)

Configuration Management
Use environment variables for:

Database credentials (Supabase URL, API keys)
Redis connection
Twilio credentials (Account SID, Auth Token, Phone Number)
Calendly API key
Google Workspace credentials (OAuth2)
LLM API keys (Groq, OpenAI, Mistral)
Active LLM provider selection
HuggingFace model paths (Whisper, Coqui TTS)

Use Django settings with environment-specific configs (development, staging, production).
Key Implementation Details
Voice Agent Flow:

Trigger: Web form submission → Ingestion Agent → Orchestrator
Orchestrator checks user preference: "Call immediately"
Orchestrator delegates to Outbound Voice Agent
Voice Agent uses Twilio to initiate call
Real-time loop: Whisper (STT) → LLM → Coqui (TTS) → Twilio
During call, agent queries Calendar Agent for availability
Books meeting if successful
Reports back to Orchestrator with result
Orchestrator triggers Email Agent (confirmation) and Reporting Agent (notify boss)

LangGraph State Machine:

Define states: INGESTION → PLANNING → ACTION → REPORTING → COMPLETE
Each agent transition logs to database
Store state snapshots in Redis
Enable replay/debugging of agent workflows

Error Handling:

Retry logic for API failures (exponential backoff)
Fallback LLM provider if primary fails
Dead letter queue for failed webhooks
Alert system for critical failures

Security & Best Practices

Input validation on all endpoints
Rate limiting (per tenant)
Secure credential storage (never in code)
API key rotation support
Audit logging for all actions
CORS configuration for web integration
SQL injection prevention (Django ORM)
Tenant data isolation verification

Performance Optimization

Pre-load Whisper and Coqui models from HuggingFace on startup to reduce latency
Connection pooling for database and Redis
Async task processing (Celery with Redis broker) for long-running operations
Cache calendar availability for 5 minutes
Batch database writes where possible

Monitoring & Logging

Structured logging (JSON format)
Log levels: DEBUG, INFO, WARNING, ERROR, CRITICAL
Track: Agent decisions, API calls, execution times, errors
Metrics to expose: API response times, agent success rates, LLM token usage

Deployment Configuration

Cloud provider ready (AWS/GCP/Azure compatible)
No Docker containers - direct server deployment
Use systemd or supervisor for process management
Nginx as reverse proxy
Gunicorn for Django application server
Celery workers for background tasks
Redis for cache and Celery broker

MVP Scope Priority
Phase 1 (Must Have):

Ingestion Agent (web form webhook)
Orchestrator with basic LangGraph workflow
Outbound Voice Agent (Twilio + Whisper + Coqui + LLM)
Calendar Agent (Google Calendar only)
Email Agent (basic confirmations)
User preferences API
LLM provider abstraction (Groq primary)
Basic authentication and tenant isolation

Phase 2 (Should Have):

Calendly integration
Context Agent with RAG
Reporting Agent
Advanced scheduling rules
Retry and error handling

Phase 3 (Nice to Have):

Email ingestion channel
CRM integration placeholder
Advanced analytics
Webhook retry mechanism

Development Guidelines

Follow Django best practices (fat models, thin views)
Use Django REST Framework for API
Type hints throughout codebase
Comprehensive docstrings
Unit tests for critical paths
Integration tests for agent workflows
Industrial standard code quality (PEP 8, linting)
Git commit messages following conventional commits

Deliverables Expected

Django project structure with all apps properly organized
Database models with migrations
API endpoints with serializers
LangChain/LangGraph agent implementations
LLM provider abstraction layer
Twilio voice integration with Whisper + Coqui
Calendar integrations (Google Workspace, Calendly)
Redis state management
Environment configuration templates
README with setup instructions
API documentation (OpenAPI/Swagger)


IMPLEMENTATION INSTRUCTIONS FOR CURSOR AI
Please implement this system incrementally, starting with:

Django project setup with proper structure
Supabase connection and authentication
Basic database models with tenant isolation
LLM provider abstraction module
Simple Orchestrator with LangGraph
Then build each agent one by one

Ask for clarification if any requirement is ambiguous. Follow industrial standards and Django best practices throughout.