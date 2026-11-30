"""
Tenant-aware data models.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
import re
from typing import Any, Optional

import pytz
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone
from encrypted_model_fields.fields import EncryptedCharField, EncryptedTextField

from .validators import validate_timezone

TENANT_SLUG_MAX_LENGTH = 63

logger = logging.getLogger(__name__)

# Agent roles shared across models
ROLE_BOSS_ASSISTANT = "boss_assistant"
ROLE_PUBLIC_ASSISTANT = "public_assistant"
ROLE_CHOICES = [
    (ROLE_BOSS_ASSISTANT, "Boss Assistant"),
    (ROLE_PUBLIC_ASSISTANT, "Public Assistant"),
]


class TimeStampedModel(models.Model):
    """Abstract base that tracks creation and modification times."""

    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantAccountQuerySet(models.QuerySet):
    def active(self) -> "TenantAccountQuerySet":
        return self.filter(is_active=True)

    def by_external_id(self, external_id: str) -> "TenantAccountQuerySet":
        return self.filter(external_id=external_id)


class TenantScopedQuerySet(models.QuerySet):
    """QuerySet helpers for models that include a tenant foreign key."""

    def for_tenant(self, tenant: "Tenant | str | uuid.UUID") -> "TenantScopedQuerySet":
        tenant_id = tenant.id if isinstance(tenant, Tenant) else tenant
        return self.filter(tenant_id=tenant_id)


class TenantScopedManager(models.Manager.from_queryset(TenantScopedQuerySet)):  # type: ignore[misc]
    def for_tenant(self, tenant: "Tenant | str | uuid.UUID") -> TenantScopedQuerySet:
        return self.get_queryset().for_tenant(tenant)


class Tenant(TimeStampedModel):
    """
    Represents a customer account.

    The Supabase JWT must contain a tenant identifier which is persisted in
    `external_id`. This allows us to associate Supabase users with local data.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    external_id = models.CharField(
        max_length=64,
        unique=True,
        help_text="Identifier provided by Supabase claims (e.g., tenant_id).",
    )
    name = models.CharField(max_length=255)
    slug = models.SlugField(
        max_length=TENANT_SLUG_MAX_LENGTH,
        unique=True,
        validators=[RegexValidator(r"^[a-z0-9-]+$", "Slug must be lowercase alphanumeric or dashes.")],
    )
    primary_contact_email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    timezone = models.CharField(
        max_length=64,
        default='UTC',
        help_text="IANA timezone identifier (e.g., 'America/New_York', 'Africa/Lagos', 'UTC')",
        validators=[validate_timezone],
    )
    metadata = models.JSONField(default=dict, blank=True)

    objects = TenantAccountQuerySet.as_manager()

    MAX_SLUG_LENGTH = TENANT_SLUG_MAX_LENGTH

    class Meta:
        db_table = "tenants"
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name

    def get_timezone(self) -> pytz.timezone:
        """
        Get pytz timezone object for this tenant.
        
        Returns:
            pytz.timezone object, defaults to UTC if invalid
        """
        try:
            return pytz.timezone(self.timezone)
        except (pytz.UnknownTimeZoneError, AttributeError, TypeError) as e:
            logger.warning(
                f"Invalid timezone '{self.timezone}' for tenant {self.id}, defaulting to UTC. Error: {e}"
            )
            return pytz.UTC
    
    def get_timezone_string(self) -> str:
        """
        Get timezone string, validated.
        
        Returns:
            Valid IANA timezone string, defaults to 'UTC'
        """
        try:
            # Validate by trying to get timezone object
            tz = pytz.timezone(self.timezone)
            return tz.zone
        except (pytz.UnknownTimeZoneError, AttributeError, TypeError):
            return 'UTC'

    def clean(self):
        reserved = set(getattr(settings, 'RESERVED_SUBDOMAINS', []))
        if self.slug in reserved:
            raise ValidationError({'slug': f"Slug '{self.slug}' is reserved."})
        if len(self.slug) > self.MAX_SLUG_LENGTH:
            raise ValidationError({'slug': f"Slug must be <= {self.MAX_SLUG_LENGTH} characters."})
        super().clean()

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    @classmethod
    def sanitize_slug(cls, raw_value: str) -> str:
        """Normalize raw slug input to lowercase kebab-case within allowed length."""
        value = (raw_value or '').lower()
        value = re.sub(r'[^a-z0-9-]+', '-', value)
        value = re.sub(r'-{2,}', '-', value)
        value = value.strip('-')
        return value[: cls.MAX_SLUG_LENGTH]

    # Backwards compatibility for older references
    _sanitize_slug = sanitize_slug

    @classmethod
    def generate_unique_slug(cls, desired_value: str) -> str:
        reserved = set(getattr(settings, 'RESERVED_SUBDOMAINS', []))
        base = cls.sanitize_slug(desired_value) or 'tenant'
        slug = base
        counter = 2

        def is_taken(candidate: str) -> bool:
            return cls.objects.filter(slug=candidate).exists()

        while not slug or slug in reserved or is_taken(slug):
            suffix = f"-{counter}"
            trimmed_base = base[: cls.MAX_SLUG_LENGTH - len(suffix)]
            slug = f"{trimmed_base}{suffix}".strip('-')
            counter += 1
        return slug

    @classmethod
    def suggest_alternative_slugs(cls, desired_value: str, limit: int = 3) -> list[str]:
        """
        Provide alternative slug suggestions without creating records.
        Ensures each suggestion is unique, non-reserved, and available.
        """
        suggestions: list[str] = []
        base = cls.sanitize_slug(desired_value) or 'tenant'
        reserved = set(getattr(settings, 'RESERVED_SUBDOMAINS', []))

        def is_available(candidate: str) -> bool:
            return bool(candidate) and candidate not in reserved and not cls.objects.filter(slug=candidate).exists()

        # Suggest the base slug if it is available
        if is_available(base):
            suggestions.append(base)

        counter = 2
        while len(suggestions) < limit:
            suffix = f"-{counter}"
            trimmed_base = base[: cls.MAX_SLUG_LENGTH - len(suffix)]
            candidate = f"{trimmed_base}{suffix}".strip('-')
            if is_available(candidate):
                suggestions.append(candidate)
            counter += 1

        # Fallback to ensure we always return something
        if not suggestions:
            suggestions.append(cls.generate_unique_slug(base))

        return suggestions[:limit]

    def _build_tenant_base_url(self, request=None) -> str:
        """
        Build the base URL for this tenant's subdomain.
        
        Args:
            request: Optional HttpRequest to detect current protocol and port
        """
        domain = getattr(settings, 'PLATFORM_DOMAIN', '').lstrip('.')
        if not domain:
            return ''
        
        # Detect protocol and port from request if available
        if request:
            scheme = 'https' if request.is_secure() else 'http'
            # Get port from request
            host_header = request.get_host()
            if ':' in host_header:
                _, port = host_header.rsplit(':', 1)
                port_str = f":{port}" if port and port not in ('80', '443') else ''
            else:
                port_str = ''
        else:
            # Fall back to settings
            scheme = getattr(settings, 'TENANT_DEFAULT_PROTOCOL', 'https').strip() or 'https'
            port = getattr(settings, 'TENANT_SUBDOMAIN_PORT', '').strip()
            port_str = port if port else ''
            
            # In development (localhost), use http and port 8000
            if domain in {'localhost', '127.0.0.1'}:
                scheme = 'http'
                if not port_str:
                    port_str = ':8000'
        
        host = f"{self.slug}.{domain}"
        base = f"{scheme}://{host}{port_str}"
        return base.rstrip('/')
    
    def get_booking_url(self, request=None) -> str:
        """Get the public booking page URL for this tenant."""
        base = self._build_tenant_base_url(request)
        return f"{base}/" if base else ''
    
    def get_boss_url(self, request=None) -> str:
        """Get the boss chat page URL for this tenant."""
        base = self._build_tenant_base_url(request)
        return f"{base}/boss/" if base else ''
    
    def get_api_base_url(self, request=None) -> str:
        """Get the API base URL for this tenant."""
        base = self._build_tenant_base_url(request)
        return f"{base}/api/" if base else ''


class TenantAwareModel(TimeStampedModel):
    """Abstract model that enforces a tenant foreign key."""

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name="%(class)ss",
    )

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        abstract = True


class TenantUser(TenantAwareModel):
    """
    Representation of an authenticated user within a tenant.
    
    Links Supabase auth users (via auth_user_id) to PostgreSQL tenant data.
    This is THE SYNC BRIDGE between Supabase Auth and PostgreSQL business data.
    
    The auth_user_id field stores the Supabase user.id (UUID) and must be unique.
    This allows us to query PostgreSQL for tenant permissions using the Supabase JWT user.id.
    """

    ROLE_OWNER = "owner"
    ROLE_ADMIN = "admin"
    ROLE_MEMBER = "member"
    ROLE_AGENT = "agent"

    ROLE_CHOICES = [
        (ROLE_OWNER, "Owner"),
        (ROLE_ADMIN, "Admin"),
        (ROLE_MEMBER, "Member"),
        (ROLE_AGENT, "Agent"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    
    # Django User (optional, for future use if needed)
    user = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='tenant_users',
        help_text="Django User (optional, not currently used - Supabase auth is primary)",
    )
    
    # Supabase auth_user_id (PRIMARY - links to Supabase user.id)
    auth_user_id = models.UUIDField(
        help_text="Supabase auth user UUID - THE SYNC LINK to Supabase user.id",
        unique=True,
        null=True,
        blank=True,
    )
    
    email = models.EmailField()
    full_name = models.CharField(max_length=255, blank=True)
    role = models.CharField(max_length=32, choices=ROLE_CHOICES, default=ROLE_MEMBER)
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)
    phone_number = models.CharField(
        max_length=20,
        blank=True,
        db_index=True,
        help_text="User's WhatsApp phone number (E.164 format, e.g., +2349052811299)",
    )
    last_notifications_seen_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the user last opened the notification panel or marked notifications as read.",
    )

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "tenant_users"
        unique_together = ("tenant", "email")
        ordering = ("email",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(user__isnull=False) | models.Q(auth_user_id__isnull=False),
                name='tenant_user_has_auth_method',
            ),
        ]

    def __str__(self) -> str:
        return f"{self.email} ({self.tenant})"
    
    def get_auth_user_id(self) -> Optional[uuid.UUID]:
        """Get the authentication user ID (Django User ID or Supabase auth_user_id)."""
        if self.user:
            return uuid.UUID(str(self.user.id))
        return self.auth_user_id


class AgentConfig(TenantAwareModel):
    """
    Stores per-tenant agent configuration including persona, behavior, and customization.
    
    This allows each tenant to customize their AI assistant's personality, tone, and behavior.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(  # allow one config per role per tenant
        Tenant,
        on_delete=models.CASCADE,
        related_name="agent_configs",
    )
    agent_role = models.CharField(max_length=32, choices=ROLE_CHOICES, default=ROLE_BOSS_ASSISTANT)
    
    # Persona & Behavior
    persona_name = models.CharField(
        max_length=100,
        blank=True,
        help_text="Name/identity of the AI assistant (e.g., 'Alex', 'Sarah', 'Executive Assistant')",
    )
    persona_description = models.TextField(
        blank=True,
        help_text="Detailed description of the assistant's personality and role",
    )
    tone = models.CharField(
        max_length=50,
        default="professional",
        help_text="Communication tone: professional, friendly, formal, casual, etc.",
    )
    language_style = models.CharField(
        max_length=50,
        default="clear",
        help_text="Language style: clear, concise, detailed, conversational, etc.",
    )
    
    # Behavior Customization
    greeting_message = models.TextField(
        blank=True,
        help_text="Custom greeting message (if empty, uses default)",
    )
    response_style = models.JSONField(
        default=dict,
        blank=True,
        help_text="Response style preferences: use_emojis, formality_level, etc.",
    )
    custom_instructions = models.TextField(
        blank=True,
        help_text="Custom instructions for the AI assistant behavior",
    )
    
    # Agent-specific settings
    chat_agent_config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Chat agent specific configuration",
    )
    calendar_agent_config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Calendar agent specific configuration",
    )
    email_agent_config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Email agent specific configuration",
    )
    
    # Metadata
    is_active = models.BooleanField(default=True)
    metadata = models.JSONField(default=dict, blank=True)

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "agent_configs"
        unique_together = ("tenant", "agent_role")

    def __str__(self) -> str:
        return f"Agent Config ({self.agent_role}) for {self.tenant.name}"


class ServiceConnection(TenantAwareModel):
    """
    Stores OAuth2 connections to external services (Google Calendar, Gmail, etc.).
    
    Allows tenants to connect services optionally during signup/login or anytime after.
    Agents check this model to determine if they have access to perform operations.
    """

    SERVICE_GOOGLE_CALENDAR = "google_calendar"
    SERVICE_GOOGLE_EMAIL = "google_email"
    SERVICE_OUTLOOK_CALENDAR = "outlook_calendar"
    SERVICE_OUTLOOK_EMAIL = "outlook_email"
    
    SERVICE_CHOICES = [
        (SERVICE_GOOGLE_CALENDAR, "Google Calendar"),
        (SERVICE_GOOGLE_EMAIL, "Gmail"),
        (SERVICE_OUTLOOK_CALENDAR, "Outlook Calendar"),
        (SERVICE_OUTLOOK_EMAIL, "Outlook Email"),
    ]

    PROVIDER_GOOGLE = "google"
    PROVIDER_MICROSOFT = "microsoft"
    
    PROVIDER_CHOICES = [
        (PROVIDER_GOOGLE, "Google"),
        (PROVIDER_MICROSOFT, "Microsoft"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    service_type = models.CharField(max_length=50, choices=SERVICE_CHOICES)
    provider = models.CharField(max_length=50, choices=PROVIDER_CHOICES)
    
    # OAuth Tokens (encrypted at rest)
    access_token = EncryptedTextField(blank=True, help_text="Encrypted OAuth access token")
    refresh_token = EncryptedTextField(blank=True, help_text="Encrypted OAuth refresh token")
    expires_at = models.DateTimeField(null=True, blank=True, help_text="Access token expiry")
    
    # Service Account Info
    service_account_id = models.CharField(
        max_length=255,
        blank=True,
        help_text="Account identifier (e.g., Google account email)",
    )
    calendar_id = models.CharField(
        max_length=255,
        blank=True,
        help_text="Calendar ID (for calendar services, e.g., 'primary')",
    )
    # Routing controls for calendar usage per role
    CAL_USAGE_PRIMARY = "primary"
    CAL_USAGE_PUBLIC = "public_bookings"
    CAL_USAGE_CHOICES = [
        (CAL_USAGE_PRIMARY, "Primary Calendar"),
        (CAL_USAGE_PUBLIC, "Public Bookings Calendar"),
    ]
    calendar_usage_type = models.CharField(
        max_length=32,
        choices=CAL_USAGE_CHOICES,
        default=CAL_USAGE_PRIMARY,
        help_text="How this connection is intended to be used by agents.",
    )
    restricted_calendar_id = models.CharField(
        max_length=255,
        blank=True,
        help_text="Calendar ID used for public bookings (if different from primary).",
    )
    
    # Status
    is_active = models.BooleanField(default=True)
    last_refreshed_at = models.DateTimeField(null=True, blank=True)
    connected_at = models.DateTimeField(default=timezone.now)
    
    # Additional data
    metadata = models.JSONField(default=dict, blank=True)

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "service_connections"
        unique_together = ("tenant", "service_type", "provider")
        indexes = [
            models.Index(fields=("tenant", "service_type")),
            models.Index(fields=("tenant", "is_active")),
        ]

    def __str__(self) -> str:
        return f"{self.get_service_type_display()} ({self.get_provider_display()}) for {self.tenant.name}"

    @property
    def is_expired(self) -> bool:
        """Check if access token is expired."""
        if not self.expires_at:
            return True
        # Ensure expires_at is timezone-aware (defensive check for existing data)
        expires_at = self.expires_at
        if timezone.is_naive(expires_at):
            # Convert naive datetime to timezone-aware (assume UTC)
            expires_at = timezone.make_aware(expires_at, dt_timezone.utc)
        return timezone.now() >= expires_at

    @property
    def needs_refresh(self) -> bool:
        """Check if token needs refresh (within 5 minutes of expiry)."""
        if not self.expires_at:
            return True
        # Ensure expires_at is timezone-aware (defensive check for existing data)
        expires_at = self.expires_at
        if timezone.is_naive(expires_at):
            # Convert naive datetime to timezone-aware (assume UTC)
            expires_at = timezone.make_aware(expires_at, dt_timezone.utc)
        refresh_threshold = expires_at - timedelta(minutes=5)
        return timezone.now() >= refresh_threshold


class UserPreference(TenantAwareModel):
    """
    Stores per-tenant user preferences such as scheduling rules or voice options.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        TenantUser,
        on_delete=models.CASCADE,
        related_name="preferences",
    )
    scheduling_rules = models.JSONField(default=dict, blank=True)
    voice_preferences = models.JSONField(default=dict, blank=True)
    working_hours = models.JSONField(default=dict, blank=True)
    locale = models.CharField(max_length=32, default="en-US")

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "user_preferences"


class TenantPreference(TenantAwareModel):
    """
    Stores tenant-level preferences for scheduling, meetings, and AI behavior.
    Phase 1: Foundation Intelligence - Comprehensive preference system.
    """
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.OneToOneField(
        Tenant,
        on_delete=models.CASCADE,
        related_name="preferences",
    )
    
    # Work Schedule Preferences
    work_start_time = models.TimeField(default="09:00")
    work_end_time = models.TimeField(default="17:00")
    work_days = models.JSONField(default=list, help_text="List of work days: ['monday', 'tuesday', ...]")
    
    # Meeting Preferences
    min_meeting_duration = models.IntegerField(default=30, help_text="Minimum meeting duration in minutes")
    max_meeting_duration = models.IntegerField(default=120, help_text="Maximum meeting duration in minutes")
    buffer_time_minutes = models.IntegerField(default=15, help_text="Buffer time between meetings")
    max_meetings_per_day = models.IntegerField(null=True, blank=True, help_text="Maximum meetings per day")
    
    # Focus Time Preferences
    focus_time_blocks = models.JSONField(default=list, help_text="[{'day': 'friday', 'start': '14:00', 'end': '17:00'}]")
    deep_work_duration = models.IntegerField(default=120, help_text="Preferred focus block length in minutes")
    
    # Communication Preferences
    reminder_lead_time = models.IntegerField(default=30, help_text="Minutes before meeting for reminder")
    daily_summary_time = models.TimeField(null=True, blank=True, help_text="When to send daily summary")
    weekly_planning_day = models.CharField(max_length=20, default="sunday")
    
    # Energy & Productivity Patterns (learned over time)
    energy_pattern = models.JSONField(default=dict, help_text="{'morning': 'high', 'afternoon': 'medium', ...}")
    preferred_meeting_times = models.JSONField(default=dict, help_text="Heatmap of accepted meetings by hour")
    
    # Personal Preferences
    no_meeting_days = models.JSONField(default=list, help_text="Days to avoid meetings: ['friday']")
    lunch_time_start = models.TimeField(default="12:00")
    lunch_time_end = models.TimeField(default="13:00")
    
    # AI Behavior Preferences
    proactivity_level = models.CharField(max_length=20, default="medium", choices=[
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
    ])
    communication_style = models.CharField(max_length=20, default="professional", choices=[
        ("casual", "Casual"),
        ("professional", "Professional"),
        ("formal", "Formal"),
    ])
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    objects: TenantScopedManager = TenantScopedManager()
    
    class Meta:
        db_table = "tenant_preferences"
    
    def __str__(self) -> str:
        return f"Preferences for {self.tenant.name}"


class Contact(TenantAwareModel):
    """Lead or contact record synced across channels."""

    SOURCE_WEB = "web"
    SOURCE_EMAIL = "email"
    SOURCE_PHONE = "phone"
    SOURCE_MANUAL = "manual"
    SOURCE_CHOICES = [
        (SOURCE_WEB, "Web"),
        (SOURCE_EMAIL, "Email"),
        (SOURCE_PHONE, "Phone"),
        (SOURCE_MANUAL, "Manual"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    external_id = models.CharField(max_length=128, blank=True)
    first_name = models.CharField(max_length=120, blank=True)
    last_name = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=64, blank=True)
    company = models.CharField(max_length=255, blank=True)
    source = models.CharField(max_length=32, choices=SOURCE_CHOICES, default=SOURCE_WEB)
    metadata = models.JSONField(default=dict, blank=True)
    tags = models.JSONField(default=list, blank=True)
    last_interacted_at = models.DateTimeField(blank=True, null=True)
    
    # Phase 1: Relationship Intelligence
    first_met_date = models.DateField(null=True, blank=True)
    last_met_date = models.DateField(null=True, blank=True)
    total_meetings = models.IntegerField(default=0)
    meeting_frequency = models.CharField(max_length=50, blank=True, help_text="'weekly', 'monthly', etc.")
    relationship_strength = models.CharField(
        max_length=20,
        default="new",
        choices=[
            ("new", "New"),
            ("occasional", "Occasional"),
            ("regular", "Regular"),
            ("key", "Key"),
        ]
    )
    
    # Context
    topics_discussed = models.JSONField(default=list, help_text="List of topics: ['budget', 'product launch', ...]")
    last_discussion_summary = models.TextField(blank=True)
    important_dates = models.JSONField(default=dict, help_text="{'birthday': '...', 'work_anniversary': '...'}")

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "contacts"
        indexes = [
            models.Index(fields=("tenant", "email")),
            models.Index(fields=("tenant", "phone")),
        ]

    def __str__(self) -> str:
        return self.email or self.phone or self.first_name or str(self.id)


class Conversation(TenantAwareModel):
    """Interaction history including embeddings for RAG."""

    CHANNEL_VOICE = "voice"
    CHANNEL_EMAIL = "email"
    CHANNEL_CHAT = "chat"
    CHANNEL_WEBHOOK = "webhook"
    CHANNEL_WHATSAPP = "whatsapp"
    CHANNEL_CHOICES = [
        (CHANNEL_VOICE, "Voice"),
        (CHANNEL_EMAIL, "Email"),
        (CHANNEL_CHAT, "Chat"),
        (CHANNEL_WEBHOOK, "Webhook"),
        (CHANNEL_WHATSAPP, "WhatsApp"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    contact = models.ForeignKey(
        Contact,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="conversations",
    )
    channel = models.CharField(max_length=32, choices=CHANNEL_CHOICES)
    subject = models.CharField(max_length=255, blank=True)
    transcript = models.TextField(blank=True)  # Deprecated: use messages instead
    messages = models.JSONField(default=list, blank=True, help_text="Structured conversation messages [{'role': 'user'|'assistant', 'content': '...', 'timestamp': '...'}]")
    summary = models.TextField(blank=True)
    embedding = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    conversation_state = models.JSONField(default=dict, blank=True)
    pending_action = models.JSONField(null=True, blank=True)
    last_topic = models.CharField(max_length=200, blank=True)
    sentiment = models.CharField(max_length=20, default="neutral")
    urgency_level = models.CharField(max_length=20, default="normal")
    is_starred = models.BooleanField(default=False, help_text="Whether this conversation is pinned/starred")
    agent_role = models.CharField(
        max_length=32,
        choices=ROLE_CHOICES,
        default=ROLE_PUBLIC_ASSISTANT,
        help_text="Which assistant handled this conversation.",
    )
    whatsapp_phone_number = models.CharField(
        max_length=20,
        blank=True,
        help_text="Customer's WhatsApp phone number (E.164 format, e.g., +2348012345678)"
    )
    whatsapp_message_sid = models.CharField(
        max_length=255,
        blank=True,
        help_text="Twilio message SID for tracking"
    )

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "conversations"
        indexes = [
            models.Index(fields=("tenant", "occurred_at")),
            models.Index(fields=("tenant", "agent_role")),
        ]

    def update_state(self, key: str, value: Any) -> None:
        """Persist arbitrary conversation state for multi-turn flows."""
        state = self.conversation_state or {}
        state[key] = value
        self.conversation_state = state
        self.save(update_fields=["conversation_state"])

    def get_state(self, key: str, default: Any = None) -> Any:
        """Retrieve stored conversation state value."""
        state = self.conversation_state or {}
        return state.get(key, default)


class CalendarEvent(TenantAwareModel):
    """Calendar event records synced with Google Workspace or Calendly."""

    STATUS_SCHEDULED = "scheduled"
    STATUS_CANCELLED = "cancelled"
    STATUS_COMPLETED = "completed"
    STATUS_RESCHEDULED = "rescheduled"
    STATUS_CHOICES = [
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_RESCHEDULED, "Rescheduled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    external_id = models.CharField(max_length=128, blank=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    timezone = models.CharField(
        max_length=64,
        default="UTC",
        help_text="IANA timezone identifier for this event",
        validators=[validate_timezone],
    )
    organizer_email = models.EmailField(blank=True)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_SCHEDULED)
    location = models.CharField(max_length=255, blank=True)
    attendees = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    
    # Phase 1: Meeting Context & Intelligence
    # Note: attendees field already exists above, but we'll enhance it
    meeting_series_id = models.UUIDField(null=True, blank=True, help_text="Link recurring meetings")
    previous_meeting_id = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="next_meetings",
        help_text="Link to previous meeting in series"
    )
    
    # AI-Generated Content
    ai_generated_agenda = models.TextField(blank=True)
    meeting_prep_notes = models.TextField(blank=True)
    related_documents = models.JSONField(default=list, blank=True, help_text="[{'name': '...', 'url': '...'}]")
    
    # Post-Meeting Data
    meeting_notes = models.TextField(blank=True)
    action_items = models.JSONField(default=list, blank=True, help_text="[{'task': '...', 'assignee': '...', 'due': '...', 'status': '...'}]")
    key_decisions = models.JSONField(default=list, blank=True)
    next_meeting_suggested = models.DateTimeField(null=True, blank=True)
    
    # Purpose field (for meeting booking)
    purpose = models.TextField(blank=True, help_text="Meeting purpose/description")

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "calendar_events"
        indexes = [
            models.Index(fields=("tenant", "start_at")),
            models.Index(fields=("tenant", "external_id")),
        ]
    
    def clean(self):
        """Validate timezone before saving."""
        super().clean()
        try:
            pytz.timezone(self.timezone)
        except (pytz.UnknownTimeZoneError, AttributeError, TypeError):
            raise ValidationError({
                'timezone': f'Invalid timezone: {self.timezone}. '
                           f'Must be a valid IANA timezone identifier (e.g., "America/New_York", "UTC").'
            })
    
    def save(self, *args, **kwargs):
        """Save with validation."""
        # Only run full_clean if not explicitly skipped
        if not kwargs.pop('skip_validation', False):
            self.full_clean()
        super().save(*args, **kwargs)
    
    def get_local_start_time(self) -> datetime:
        """
        Get start time in event's timezone.
        
        Returns:
            Timezone-aware datetime in event's timezone
        """
        try:
            event_tz = pytz.timezone(self.timezone)
        except pytz.UnknownTimeZoneError:
            event_tz = pytz.UTC
        return self.start_at.astimezone(event_tz)
    
    def get_local_end_time(self) -> datetime:
        """
        Get end time in event's timezone.
        
        Returns:
            Timezone-aware datetime in event's timezone
        """
        try:
            event_tz = pytz.timezone(self.timezone)
        except pytz.UnknownTimeZoneError:
            event_tz = pytz.UTC
        return self.end_at.astimezone(event_tz)


class ScheduledNotification(TenantAwareModel):
    """
    Phase 2: Scheduled notifications for reminders, follow-ups, and daily summaries.
    """
    
    NOTIFICATION_MEETING_REMINDER = "meeting_reminder"
    NOTIFICATION_DAILY_SUMMARY = "daily_summary"
    NOTIFICATION_FOLLOW_UP = "follow_up"
    NOTIFICATION_WELLNESS = "wellness"
    NOTIFICATION_FOCUS_TIME = "focus_time"
    NOTIFICATION_TASK_REMINDER = "task_reminder"
    
    NOTIFICATION_CHOICES = [
        (NOTIFICATION_MEETING_REMINDER, "Meeting Reminder"),
        (NOTIFICATION_DAILY_SUMMARY, "Daily Summary"),
        (NOTIFICATION_FOLLOW_UP, "Follow-up"),
        (NOTIFICATION_WELLNESS, "Wellness"),
        (NOTIFICATION_FOCUS_TIME, "Focus Time"),
        (NOTIFICATION_TASK_REMINDER, "Task Reminder"),
    ]
    
    CHANNEL_EMAIL = "email"
    CHANNEL_WHATSAPP = "whatsapp"
    CHANNEL_SLACK = "slack"
    
    CHANNEL_CHOICES = [
        (CHANNEL_EMAIL, "Email"),
        (CHANNEL_WHATSAPP, "WhatsApp"),
        (CHANNEL_SLACK, "Slack"),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    notification_type = models.CharField(max_length=50, choices=NOTIFICATION_CHOICES)
    related_event = models.ForeignKey(
        CalendarEvent,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="scheduled_notifications"
    )
    scheduled_time = models.DateTimeField(help_text="When to send this notification")
    sent = models.BooleanField(default=False)
    sent_at = models.DateTimeField(null=True, blank=True)
    content = models.TextField(help_text="Notification content/message")
    subject = models.CharField(max_length=255, blank=True, help_text="Email subject or notification title")
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default=CHANNEL_EMAIL)
    metadata = models.JSONField(default=dict, blank=True)
    
    objects: TenantScopedManager = TenantScopedManager()
    
    class Meta:
        db_table = "scheduled_notifications"
        indexes = [
            models.Index(fields=("tenant", "scheduled_time", "sent")),
            models.Index(fields=("tenant", "notification_type")),
            models.Index(fields=("scheduled_time", "sent")),  # For querying due notifications
        ]
        ordering = ["scheduled_time"]
    
    def __str__(self) -> str:
        return f"{self.notification_type} for {self.tenant.name} at {self.scheduled_time}"


class Task(TenantAwareModel):
    """
    User task for day ordering and reminders.
    When scheduled_at is reached, a reminder is sent via WhatsApp (ScheduledNotification).
    """
    STATUS_SCHEDULED = "scheduled"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    
    STATUS_CHOICES = [
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    scheduled_at = models.DateTimeField(help_text="When the task is due (UTC)")
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_SCHEDULED,
    )
    reminder_sent = models.BooleanField(default=False)
    
    objects: TenantScopedManager = TenantScopedManager()
    
    class Meta:
        db_table = "tenancy_task"
        indexes = [
            models.Index(fields=("tenant", "scheduled_at")),
            models.Index(fields=("tenant", "status")),
        ]
        ordering = ["scheduled_at"]
    
    def __str__(self) -> str:
        return f"{self.title} at {self.scheduled_at}"


class AgentExecution(TenantAwareModel):
    """Audit log of agent workflows executed through the orchestrator."""

    STATUS_PENDING = "pending"
    STATUS_RUNNING = "running"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"
    STATUS_RETRY = "retry"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_RUNNING, "Running"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_FAILED, "Failed"),
        (STATUS_RETRY, "Retry Scheduled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    agent_type = models.CharField(max_length=120)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_PENDING)
    correlation_id = models.CharField(max_length=128, blank=True)
    input_payload = models.JSONField(default=dict, blank=True)
    output_payload = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    agent_role = models.CharField(
        max_length=32,
        choices=ROLE_CHOICES,
        default=ROLE_PUBLIC_ASSISTANT,
        help_text="Role context in which the agent executed.",
    )

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "agent_executions"
        indexes = [
            models.Index(fields=("tenant", "agent_type")),
            models.Index(fields=("tenant", "status")),
            models.Index(fields=("tenant", "agent_role")),
        ]

    @property
    def duration_seconds(self) -> Optional[float]:
        if self.started_at and self.completed_at:
            delta = self.completed_at - self.started_at
            return delta.total_seconds()
        return None


class WebhookLog(TenantAwareModel):
    """Stores raw webhook events received by the system."""

    STATUS_RECEIVED = "received"
    STATUS_PROCESSED = "processed"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = [
        (STATUS_RECEIVED, "Received"),
        (STATUS_PROCESSED, "Processed"),
        (STATUS_FAILED, "Failed"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.CharField(max_length=64)
    event_type = models.CharField(max_length=128, blank=True)
    payload = models.JSONField()
    received_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default=STATUS_RECEIVED)
    response_status = models.PositiveIntegerField(null=True, blank=True)
    error = models.TextField(blank=True)

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "webhooks_log"
        indexes = [
            models.Index(fields=("tenant", "source")),
            models.Index(fields=("tenant", "received_at")),
        ]


class LLMUsage(TenantAwareModel):
    """Tracks LLM provider utilisation and costs."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=64)
    model = models.CharField(max_length=128)
    prompt_tokens = models.PositiveIntegerField(default=0)
    completion_tokens = models.PositiveIntegerField(default=0)
    total_tokens = models.PositiveIntegerField(default=0)
    cost = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    currency = models.CharField(max_length=8, default="USD")
    metadata = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "llm_usage"
        indexes = [
            models.Index(fields=("tenant", "occurred_at")),
            models.Index(fields=("tenant", "provider")),
        ]

    def update_token_counts(self) -> None:
        self.total_tokens = self.prompt_tokens + self.completion_tokens

    def save(self, *args, **kwargs):
        self.update_token_counts()
        super().save(*args, **kwargs)


class CapabilityPolicy(TenantAwareModel):
    """
    Per-role capability and redaction policy, enforced at tool-call boundaries.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    agent_role = models.CharField(max_length=32, choices=ROLE_CHOICES)
    allowed_tools = models.JSONField(default=list, blank=True, help_text="List of allowed tool scopes, e.g., 'calendar.freeBusy.read'.")
    redaction_rules = models.JSONField(default=dict, blank=True, help_text="Redaction settings, e.g., strip_internal_emails, drop_fields.")
    context_max_tokens = models.PositiveIntegerField(default=2048)
    llm_temperature_override = models.FloatField(null=True, blank=True)

    objects: TenantScopedManager = TenantScopedManager()

    class Meta:
        db_table = "capability_policies"
        unique_together = ("tenant", "agent_role")
