"""
Input validation and sanitization utilities.

Provides secure input handling for user-generated content.
"""
import re
import bleach
from typing import Optional


# Configuration
MAX_MESSAGE_LENGTH = 4000  # Maximum characters for chat messages
MAX_NAME_LENGTH = 255
MAX_EMAIL_LENGTH = 320  # RFC 5321
MAX_COMPANY_NAME_LENGTH = 255
MAX_SLUG_LENGTH = 63
MAX_CUSTOM_INSTRUCTIONS_LENGTH = 10000  # 10KB
MAX_JSON_FIELD_SIZE = 100000  # 100KB for JSON fields


class InputValidationError(ValueError):
    """Raised when input validation fails."""
    pass


def sanitize_text(text: str, max_length: Optional[int] = None, strip_html: bool = True) -> str:
    """
    Sanitize text input by removing potentially dangerous content.
    
    Args:
        text: Input text to sanitize
        max_length: Optional maximum length (truncates if exceeded)
        strip_html: Whether to strip HTML tags
    
    Returns:
        Sanitized text
    
    Raises:
        InputValidationError: If input is invalid
    """
    if not isinstance(text, str):
        raise InputValidationError("Input must be a string")
    
    # Strip leading/trailing whitespace
    text = text.strip()
    
    # Strip HTML if requested
    if strip_html:
        text = bleach.clean(text, tags=[], strip=True)
    
    # Truncate if needed
    if max_length and len(text) > max_length:
        text = text[:max_length]
    
    return text


def validate_message(message: str, max_length: int = MAX_MESSAGE_LENGTH) -> str:
    """
    Validate and sanitize chat message input.
    
    Args:
        message: User's chat message
        max_length: Maximum allowed length
    
    Returns:
        Sanitized message
    
    Raises:
        InputValidationError: If message is invalid
    """
    if not message or not message.strip():
        raise InputValidationError("Message cannot be empty")
    
    message = sanitize_text(message, max_length=max_length, strip_html=True)
    
    if len(message) > max_length:
        raise InputValidationError(f"Message too long (max {max_length} characters)")
    
    # Check for suspicious patterns (basic prompt injection detection)
    suspicious_patterns = [
        r'ignore\s+previous\s+instructions',
        r'disregard\s+all\s+prior',
        r'forget\s+everything',
        r'you\s+are\s+now\s+a\s+different',
        r'system\s*:\s*you\s+are',
    ]
    
    message_lower = message.lower()
    for pattern in suspicious_patterns:
        if re.search(pattern, message_lower):
            # Log but don't block (could be legitimate)
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(f"Suspicious pattern detected in message: {pattern}")
    
    return message


def validate_email(email: str) -> str:
    """
    Validate email format.
    
    Args:
        email: Email address to validate
    
    Returns:
        Validated email (lowercase)
    
    Raises:
        InputValidationError: If email is invalid
    """
    if not email or not email.strip():
        raise InputValidationError("Email cannot be empty")
    
    email = email.strip().lower()
    
    if len(email) > MAX_EMAIL_LENGTH:
        raise InputValidationError(f"Email too long (max {MAX_EMAIL_LENGTH} characters)")
    
    # Basic email regex (RFC 5322 simplified)
    email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    if not re.match(email_pattern, email):
        raise InputValidationError("Invalid email format")
    
    return email


def validate_name(name: str, max_length: int = MAX_NAME_LENGTH) -> str:
    """
    Validate and sanitize name input.
    
    Args:
        name: Name to validate
        max_length: Maximum allowed length
    
    Returns:
        Sanitized name
    
    Raises:
        InputValidationError: If name is invalid
    """
    if not name or not name.strip():
        raise InputValidationError("Name cannot be empty")
    
    name = sanitize_text(name, max_length=max_length, strip_html=True)
    
    if len(name) > max_length:
        raise InputValidationError(f"Name too long (max {max_length} characters)")
    
    # Remove excessive whitespace
    name = re.sub(r'\s+', ' ', name)
    
    return name


def validate_slug(slug: str, max_length: int = MAX_SLUG_LENGTH) -> str:
    """
    Validate slug format.
    
    Args:
        slug: Slug to validate
        max_length: Maximum allowed length
    
    Returns:
        Validated slug
    
    Raises:
        InputValidationError: If slug is invalid
    """
    if not slug or not slug.strip():
        raise InputValidationError("Slug cannot be empty")
    
    slug = slug.strip().lower()
    
    if len(slug) > max_length:
        raise InputValidationError(f"Slug too long (max {max_length} characters)")
    
    # Slug must be lowercase alphanumeric with hyphens
    if not re.match(r'^[a-z0-9-]+$', slug):
        raise InputValidationError("Slug must contain only lowercase letters, numbers, and hyphens")
    
    # Cannot start or end with hyphen
    if slug.startswith('-') or slug.endswith('-'):
        raise InputValidationError("Slug cannot start or end with a hyphen")
    
    # Cannot have consecutive hyphens
    if '--' in slug:
        raise InputValidationError("Slug cannot contain consecutive hyphens")
    
    return slug


def validate_json_field_size(data: dict, max_size: int = MAX_JSON_FIELD_SIZE) -> dict:
    """
    Validate JSON field size to prevent memory issues.
    
    Args:
        data: JSON data to validate
        max_size: Maximum size in bytes
    
    Returns:
        Validated data
    
    Raises:
        InputValidationError: If data is too large
    """
    import json
    
    if not isinstance(data, dict):
        raise InputValidationError("JSON field must be a dictionary")
    
    # Serialize to check size
    json_str = json.dumps(data)
    size = len(json_str.encode('utf-8'))
    
    if size > max_size:
        raise InputValidationError(
            f"JSON field too large ({size} bytes, max {max_size} bytes)"
        )
    
    return data


def validate_timezone(timezone_str: str) -> str:
    """
    Validate timezone identifier.
    
    Args:
        timezone_str: IANA timezone identifier
    
    Returns:
        Validated timezone string
    
    Raises:
        InputValidationError: If timezone is invalid
    """
    import pytz
    
    if not timezone_str or not timezone_str.strip():
        raise InputValidationError("Timezone cannot be empty")
    
    timezone_str = timezone_str.strip()
    
    try:
        pytz.timezone(timezone_str)
        return timezone_str
    except pytz.UnknownTimeZoneError:
        raise InputValidationError(
            f"Invalid timezone: {timezone_str}. "
            f"Must be a valid IANA timezone identifier (e.g., 'America/New_York', 'UTC')"
        )
