"""
Validators for tenancy models.
"""
from __future__ import annotations

import pytz
from django.core.exceptions import ValidationError


def validate_timezone(value: str) -> None:
    """
    Validate that value is a valid IANA timezone identifier.
    
    Args:
        value: Timezone string to validate
    
    Raises:
        ValidationError: If timezone is invalid
    """
    if not value:
        raise ValidationError("Timezone cannot be empty")
    
    if not isinstance(value, str):
        raise ValidationError("Timezone must be a string")
    
    try:
        pytz.timezone(value)
    except pytz.UnknownTimeZoneError:
        raise ValidationError(f"{value} is not a valid IANA timezone identifier")
    except Exception as e:
        raise ValidationError(f"Invalid timezone format: {str(e)}")

