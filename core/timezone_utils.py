"""
Timezone utilities for consistent timezone handling across the application.

This module provides utilities for working with timezones, including:
- Timezone conversion
- DST (Daylight Saving Time) transition handling
- Timezone validation
- Default timezone management
"""
import logging
from datetime import datetime, timezone as dt_timezone
from typing import Optional

import pytz
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

# Default timezone (UTC)
DEFAULT_TIMEZONE = pytz.UTC

# Common timezone aliases
TIMEZONE_ALIASES = {
    "PST": "America/Los_Angeles",
    "PDT": "America/Los_Angeles",
    "MST": "America/Denver",
    "MDT": "America/Denver",
    "CST": "America/Chicago",
    "CDT": "America/Chicago",
    "EST": "America/New_York",
    "EDT": "America/New_York",
}


def get_timezone(tz_string: Optional[str] = None) -> pytz.tzinfo.BaseTzInfo:
    """
    Get a pytz timezone object from a timezone string.
    
    Args:
        tz_string: Timezone string (e.g., "America/New_York", "PST", "UTC")
                  If None, returns the default timezone from settings or UTC.
    
    Returns:
        pytz timezone object
    
    Raises:
        pytz.UnknownTimeZoneError: If timezone string is invalid
    """
    if not tz_string:
        # Try to get from Django settings
        django_tz = getattr(settings, 'TIME_ZONE', 'UTC')
        try:
            return pytz.timezone(django_tz)
        except pytz.UnknownTimeZoneError:
            logger.warning(f"Invalid timezone in settings: {django_tz}, falling back to UTC")
            return DEFAULT_TIMEZONE
    
    # Check for common aliases
    tz_string = TIMEZONE_ALIASES.get(tz_string.upper(), tz_string)
    
    try:
        return pytz.timezone(tz_string)
    except pytz.UnknownTimeZoneError:
        logger.warning(f"Unknown timezone: {tz_string}, falling back to UTC")
        return DEFAULT_TIMEZONE


def make_aware(dt: datetime, tz: Optional[pytz.tzinfo.BaseTzInfo] = None) -> datetime:
    """
    Make a naive datetime timezone-aware.
    
    Handles DST transitions properly using pytz.localize().
    
    Args:
        dt: Naive datetime to make aware
        tz: Timezone to use (defaults to settings.TIME_ZONE or UTC)
    
    Returns:
        Timezone-aware datetime
    """
    if timezone.is_aware(dt):
        return dt
    
    if tz is None:
        tz = get_timezone()
    
    # Use localize() to handle DST transitions properly
    try:
        # is_dst=None makes pytz raise for ambiguous/non-existent times; with
        # the default (is_dst=False) these handlers were dead code.
        return tz.localize(dt, is_dst=None)
    except pytz.AmbiguousTimeError:
        # During "fall back" DST transition, time is ambiguous
        # Default to DST=False (standard time)
        logger.warning(f"Ambiguous time during DST transition: {dt}, using standard time")
        return tz.localize(dt, is_dst=False)
    except pytz.NonExistentTimeError:
        # During "spring forward" DST transition, time doesn't exist
        # Default to DST=True (daylight time)
        logger.warning(f"Non-existent time during DST transition: {dt}, using daylight time")
        # normalize() turns the non-existent wall time into a real one.
        return tz.normalize(tz.localize(dt, is_dst=True))


def convert_to_timezone(dt: datetime, target_tz: pytz.tzinfo.BaseTzInfo) -> datetime:
    """
    Convert a datetime to a different timezone.
    
    Args:
        dt: Datetime to convert (can be naive or aware)
        target_tz: Target timezone
    
    Returns:
        Datetime in target timezone
    """
    # Make aware if naive
    if timezone.is_naive(dt):
        dt = make_aware(dt)
    
    # Convert to target timezone
    return dt.astimezone(target_tz)


def convert_to_utc(dt: datetime) -> datetime:
    """
    Convert a datetime to UTC.
    
    Args:
        dt: Datetime to convert (can be naive or aware)
    
    Returns:
        Datetime in UTC
    """
    return convert_to_timezone(dt, pytz.UTC)


def now_in_timezone(tz: Optional[pytz.tzinfo.BaseTzInfo] = None) -> datetime:
    """
    Get current datetime in a specific timezone.
    
    Args:
        tz: Timezone (defaults to settings.TIME_ZONE or UTC)
    
    Returns:
        Current datetime in specified timezone
    """
    if tz is None:
        tz = get_timezone()
    
    return timezone.now().astimezone(tz)


def format_datetime(
    dt: datetime,
    fmt: str = "%Y-%m-%d %H:%M:%S %Z",
    tz: Optional[pytz.tzinfo.BaseTzInfo] = None
) -> str:
    """
    Format a datetime for display.
    
    Args:
        dt: Datetime to format
        fmt: Format string (default: "YYYY-MM-DD HH:MM:SS TZ")
        tz: Target timezone (if None, uses datetime's current timezone)
    
    Returns:
        Formatted datetime string
    """
    if tz is not None:
        dt = convert_to_timezone(dt, tz)
    elif timezone.is_naive(dt):
        dt = make_aware(dt)
    
    return dt.strftime(fmt)


def parse_datetime(
    dt_string: str,
    tz: Optional[pytz.tzinfo.BaseTzInfo] = None,
    fmt: Optional[str] = None
) -> datetime:
    """
    Parse a datetime string into a timezone-aware datetime.
    
    Args:
        dt_string: Datetime string to parse
        tz: Timezone to assume for naive datetimes (defaults to settings.TIME_ZONE)
        fmt: Format string (if None, tries common formats)
    
    Returns:
        Timezone-aware datetime
    
    Raises:
        ValueError: If datetime string cannot be parsed
    """
    if fmt:
        dt = datetime.strptime(dt_string, fmt)
    else:
        # Try common formats
        from dateutil import parser
        dt = parser.isoparse(dt_string) if 'T' in dt_string else parser.parse(dt_string)
    
    # Make aware if naive
    if timezone.is_naive(dt):
        dt = make_aware(dt, tz)
    
    return dt


def handle_dst_transition(
    naive_dt: datetime,
    tz: pytz.tzinfo.BaseTzInfo,
    prefer_dst: bool = True
) -> datetime:
    """
    Handle DST transitions when localizing a naive datetime.
    
    This is a wrapper around make_aware() with explicit DST preference.
    
    Args:
        naive_dt: Naive datetime to localize
        tz: Target timezone
        prefer_dst: If True, prefer daylight time during ambiguous periods
    
    Returns:
        Timezone-aware datetime
    """
    try:
        # is_dst=None so the DST handlers below actually run.
        return tz.localize(naive_dt, is_dst=None)
    except pytz.AmbiguousTimeError:
        # During "fall back" DST transition
        logger.info(f"Ambiguous time during DST transition: {naive_dt}")
        return tz.localize(naive_dt, is_dst=prefer_dst)
    except pytz.NonExistentTimeError:
        # During "spring forward" DST transition
        logger.info(f"Non-existent time during DST transition: {naive_dt}")
        return tz.normalize(tz.localize(naive_dt, is_dst=prefer_dst))


def get_user_timezone(user_tz_string: Optional[str] = None) -> pytz.tzinfo.BaseTzInfo:
    """
    Get user's timezone, with fallback to default.
    
    Args:
        user_tz_string: User's timezone string (from preferences, etc.)
    
    Returns:
        pytz timezone object
    """
    if user_tz_string:
        try:
            return get_timezone(user_tz_string)
        except Exception as e:
            logger.warning(f"Invalid user timezone '{user_tz_string}': {e}")
    
    # Fallback to default
    return get_timezone()


def is_dst(dt: datetime, tz: Optional[pytz.tzinfo.BaseTzInfo] = None) -> bool:
    """
    Check if a datetime is in Daylight Saving Time.
    
    Args:
        dt: Datetime to check
        tz: Timezone (if None, uses datetime's timezone)
    
    Returns:
        True if in DST, False otherwise
    """
    if tz is not None:
        dt = convert_to_timezone(dt, tz)
    elif timezone.is_naive(dt):
        dt = make_aware(dt)
    
    # Check if DST offset is non-zero
    return bool(dt.dst())


# Convenience functions for common operations

def to_rfc3339(dt: datetime) -> str:
    """
    Convert datetime to RFC3339 format (used by Google Calendar API).
    
    Args:
        dt: Datetime to convert
    
    Returns:
        RFC3339 formatted string
    """
    if timezone.is_naive(dt):
        dt = make_aware(dt)
    
    # Convert to UTC for RFC3339
    dt_utc = convert_to_utc(dt)
    return dt_utc.strftime('%Y-%m-%dT%H:%M:%SZ')


def from_rfc3339(rfc_string: str) -> datetime:
    """
    Parse RFC3339 datetime string (used by Google Calendar API).
    
    Args:
        rfc_string: RFC3339 formatted string
    
    Returns:
        Timezone-aware datetime in UTC
    """
    from dateutil import parser
    dt = parser.isoparse(rfc_string)
    
    if timezone.is_naive(dt):
        # Assume UTC if no timezone info
        dt = pytz.UTC.localize(dt)
    
    return dt

