"""
Custom exceptions for better error handling.

Provides specific exception types for different error scenarios,
making error handling more explicit and maintainable.
"""


class AIAssistantException(Exception):
    """Base exception for all AI Assistant errors."""
    pass


# Authentication Errors
class AuthenticationError(AIAssistantException):
    """Base class for authentication errors."""
    pass


class InvalidCredentialsError(AuthenticationError):
    """Invalid username or password."""
    pass


class TokenExpiredError(AuthenticationError):
    """JWT token has expired."""
    pass


class TokenInvalidError(AuthenticationError):
    """JWT token is invalid or malformed."""
    pass


class SupabaseConnectionError(AuthenticationError):
    """Cannot connect to Supabase authentication service."""
    pass


# Tenant Errors
class TenantError(AIAssistantException):
    """Base class for tenant-related errors."""
    pass


class TenantNotFoundError(TenantError):
    """Tenant does not exist."""
    pass


class TenantInactiveError(TenantError):
    """Tenant exists but is inactive."""
    pass


class TenantPermissionError(TenantError):
    """User does not have permission for this tenant operation."""
    pass


# Service Connection Errors
class ServiceConnectionError(AIAssistantException):
    """Base class for external service connection errors."""
    pass


class OAuthTokenExpiredError(ServiceConnectionError):
    """OAuth token has expired and needs refresh."""
    pass


class OAuthRefreshFailedError(ServiceConnectionError):
    """Failed to refresh OAuth token."""
    pass


class GoogleCalendarError(ServiceConnectionError):
    """Error communicating with Google Calendar API."""
    pass


class GmailError(ServiceConnectionError):
    """Error communicating with Gmail API."""
    pass


# LLM Errors
class LLMError(AIAssistantException):
    """Base class for LLM provider errors."""
    pass


class LLMProviderUnavailableError(LLMError):
    """LLM provider is unavailable or not configured."""
    pass


class LLMRateLimitError(LLMError):
    """LLM provider rate limit exceeded."""
    pass


class LLMAPIError(LLMError):
    """LLM API returned an error."""
    pass


# Agent Errors
class AgentError(AIAssistantException):
    """Base class for agent execution errors."""
    pass


class AgentNotFoundError(AgentError):
    """Requested agent does not exist."""
    pass


class AgentExecutionError(AgentError):
    """Agent execution failed."""
    pass


class CoordinatorError(AgentError):
    """Coordinator routing failed."""
    pass


# Validation Errors
class ValidationError(AIAssistantException):
    """Base class for validation errors."""
    pass


class InvalidTimezoneError(ValidationError):
    """Invalid timezone identifier."""
    pass


class InvalidSlugError(ValidationError):
    """Invalid tenant slug."""
    pass


class InvalidDateTimeError(ValidationError):
    """Invalid date/time format or value."""
    pass


# Rate Limiting Errors
class RateLimitError(AIAssistantException):
    """Rate limit exceeded."""
    pass
