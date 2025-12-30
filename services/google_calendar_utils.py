"""
Google Calendar API Utilities - Best Practices Implementation

This module implements Google Calendar API best practices:
1. freeBusy API for efficient availability checking
2. Exponential backoff for rate limit handling
3. Partial responses using fields parameter
4. Incremental sync with sync tokens
5. Batch request support
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from googleapiclient.errors import HttpError
from googleapiclient.http import BatchHttpRequest

logger = logging.getLogger(__name__)


class GoogleCalendarAPIError(Exception):
    """Base exception for Google Calendar API errors."""
    pass


class RateLimitError(GoogleCalendarAPIError):
    """Raised when rate limit is exceeded."""
    def __init__(self, message: str, retry_after: Optional[int] = None):
        super().__init__(message)
        self.retry_after = retry_after


class QuotaExceededError(GoogleCalendarAPIError):
    """Raised when quota is exceeded."""
    pass


def execute_with_retry(
    api_call,
    max_retries: int = 3,
    initial_backoff: float = 1.0,
    max_backoff: float = 60.0,
    exponential_base: float = 2.0,
):
    """
    Execute API call with exponential backoff retry logic.
    
    Handles:
    - Rate limit errors (429, 403 with rateLimitExceeded)
    - Quota exceeded errors (403 with quotaExceeded)
    - Transient errors (500, 503)
    
    Args:
        api_call: Callable that returns API response
        max_retries: Maximum number of retry attempts
        initial_backoff: Initial backoff time in seconds
        max_backoff: Maximum backoff time in seconds
        exponential_base: Base for exponential backoff calculation
    
    Returns:
        API response
    
    Raises:
        RateLimitError: If rate limit exceeded after all retries
        QuotaExceededError: If quota exceeded
        HttpError: For other HTTP errors
    """
    last_error = None
    
    for attempt in range(max_retries + 1):
        try:
            return api_call()
        except HttpError as e:
            error_code = e.resp.status if hasattr(e, 'resp') else None
            error_reason = None
            
            # Parse error details
            try:
                error_details = e.error_details if hasattr(e, 'error_details') else []
                for detail in error_details:
                    if hasattr(detail, 'reason'):
                        error_reason = detail.reason
                        break
            except:
                pass
            
            # Check for rate limit errors
            is_rate_limit = (
                error_code == 429 or
                (error_code == 403 and error_reason in ['rateLimitExceeded', 'userRateLimitExceeded'])
            )
            
            # Check for quota errors
            is_quota_exceeded = (
                error_code == 403 and error_reason == 'quotaExceeded'
            )
            
            # Check for transient errors
            is_transient = error_code in [500, 503, 502, 504]
            
            if is_quota_exceeded:
                logger.error(f"Quota exceeded: {e}")
                raise QuotaExceededError(f"Google Calendar API quota exceeded: {str(e)}")
            
            if is_rate_limit or is_transient:
                if attempt < max_retries:
                    # Calculate backoff time
                    backoff_time = min(
                        initial_backoff * (exponential_base ** attempt),
                        max_backoff
                    )
                    
                    # Check for Retry-After header
                    retry_after = None
                    if hasattr(e, 'resp') and e.resp:
                        retry_after_header = e.resp.get('retry-after')
                        if retry_after_header:
                            try:
                                retry_after = int(retry_after_header)
                                backoff_time = max(backoff_time, retry_after)
                            except ValueError:
                                pass
                    
                    logger.warning(
                        f"API call failed (attempt {attempt + 1}/{max_retries + 1}): "
                        f"{error_code} {error_reason}. Retrying in {backoff_time:.1f}s..."
                    )
                    time.sleep(backoff_time)
                    last_error = e
                    continue
                else:
                    # All retries exhausted
                    if is_rate_limit:
                        retry_after = None
                        if hasattr(e, 'resp') and e.resp:
                            retry_after_header = e.resp.get('retry-after')
                            if retry_after_header:
                                try:
                                    retry_after = int(retry_after_header)
                                except ValueError:
                                    pass
                        raise RateLimitError(
                            f"Rate limit exceeded after {max_retries} retries: {str(e)}",
                            retry_after=retry_after
                        )
                    else:
                        raise
            
            # Non-retryable error
            raise
    
    # Should never reach here, but just in case
    if last_error:
        raise last_error
    raise RuntimeError("Unexpected error in execute_with_retry")


def check_availability_freebusy(
    calendar_service,
    calendar_id: str,
    time_min: datetime,
    time_max: datetime,
    timezone: str = 'UTC',
) -> Dict[str, Any]:
    """
    Check calendar availability using freeBusy API (more efficient than events().list()).
    
    The freeBusy API is specifically designed for availability checking and is much
    more efficient than fetching all events and checking overlaps manually.
    
    Args:
        calendar_service: Google Calendar API service instance
        calendar_id: Calendar ID to check
        time_min: Start time (timezone-aware datetime)
        time_max: End time (timezone-aware datetime)
        timezone: Timezone string (IANA format, e.g., 'America/New_York')
    
    Returns:
        Dict with 'calendars' key containing busy periods
        Example: {
            'calendars': {
                'primary': {
                    'busy': [
                        {'start': '2024-01-01T10:00:00Z', 'end': '2024-01-01T11:00:00Z'}
                    ]
                }
            }
        }
    """
    # Ensure times are timezone-aware and convert to UTC
    if time_min.tzinfo is None:
        from django.utils import timezone as django_timezone
        time_min = django_timezone.make_aware(time_min)
    if time_max.tzinfo is None:
        from django.utils import timezone as django_timezone
        time_max = django_timezone.make_aware(time_max)
    
    # Convert to UTC for API
    time_min_utc = time_min.astimezone(timezone.utc) if hasattr(timezone, 'utc') else time_min
    time_max_utc = time_max.astimezone(timezone.utc) if hasattr(timezone, 'utc') else time_max
    
    # Format as RFC3339
    time_min_str = time_min_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
    time_max_str = time_max_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
    
    # Build freeBusy request
    freebusy_request = {
        'timeMin': time_min_str,
        'timeMax': time_max_str,
        'timeZone': timezone,
        'items': [{'id': calendar_id}]
    }
    
    def api_call():
        return calendar_service.freebusy().query(body=freebusy_request).execute()
    
    logger.info(f"Checking availability using freeBusy API: {time_min_str} to {time_max_str}")
    
    try:
        response = execute_with_retry(api_call)
        return response
    except Exception as e:
        logger.error(f"freeBusy API call failed: {e}", exc_info=True)
        raise


def is_time_slot_available(
    calendar_service,
    calendar_id: str,
    start_time: datetime,
    end_time: datetime,
    timezone: str = 'UTC',
) -> bool:
    """
    Check if a specific time slot is available using freeBusy API.
    
    This is more efficient than fetching all events and checking overlaps.
    
    Args:
        calendar_service: Google Calendar API service instance
        calendar_id: Calendar ID to check
        start_time: Slot start time (timezone-aware)
        end_time: Slot end time (timezone-aware)
        timezone: Timezone string (IANA format)
    
    Returns:
        True if slot is available, False if busy
    """
    try:
        response = check_availability_freebusy(
            calendar_service=calendar_service,
            calendar_id=calendar_id,
            time_min=start_time,
            time_max=end_time,
            timezone=timezone,
        )
        
        # Check if calendar has any busy periods
        calendar_data = response.get('calendars', {}).get(calendar_id, {})
        busy_periods = calendar_data.get('busy', [])
        
        if not busy_periods:
            logger.debug(f"Time slot {start_time} - {end_time} is AVAILABLE (no busy periods)")
            return True
        
        # If there are busy periods, the slot is not available
        logger.debug(
            f"Time slot {start_time} - {end_time} is BUSY "
            f"({len(busy_periods)} busy period(s))"
        )
        return False
        
    except Exception as e:
        logger.error(f"Failed to check availability: {e}", exc_info=True)
        # On error, assume busy (fail-safe)
        return False


def list_events_partial(
    calendar_service,
    calendar_id: str,
    time_min: datetime,
    time_max: datetime,
    fields: Optional[str] = None,
    max_results: int = 250,
    single_events: bool = True,
    order_by: str = 'startTime',
) -> Dict[str, Any]:
    """
    List calendar events with partial response optimization.
    
    Uses the 'fields' parameter to request only necessary data, reducing
    payload size and improving response times.
    
    Args:
        calendar_service: Google Calendar API service instance
        calendar_id: Calendar ID
        time_min: Start time (timezone-aware)
        time_max: End time (timezone-aware)
        fields: Fields to request (default: minimal set for listing)
        max_results: Maximum number of results
        single_events: Expand recurring events
        order_by: Sort order ('startTime' or 'updated')
    
    Returns:
        Events list response
    """
    # Default fields for efficient listing (only what we need)
    if fields is None:
        fields = 'items(id,summary,start,end,status,attendees),nextPageToken'
    
    # Ensure times are timezone-aware and convert to UTC
    if time_min.tzinfo is None:
        from django.utils import timezone as django_timezone
        time_min = django_timezone.make_aware(time_min)
    if time_max.tzinfo is None:
        from django.utils import timezone as django_timezone
        time_max = django_timezone.make_aware(time_max)
    
    # Convert to UTC
    time_min_utc = time_min.astimezone(timezone.utc) if hasattr(timezone, 'utc') else time_min
    time_max_utc = time_max.astimezone(timezone.utc) if hasattr(timezone, 'utc') else time_max
    
    # Format as RFC3339
    time_min_str = time_min_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
    time_max_str = time_max_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
    
    def api_call():
        return calendar_service.events().list(
            calendarId=calendar_id,
            timeMin=time_min_str,
            timeMax=time_max_str,
            maxResults=max_results,
            singleEvents=single_events,
            orderBy=order_by,
            fields=fields,  # Partial response optimization
        ).execute()
    
    logger.debug(f"Listing events with partial response: {time_min_str} to {time_max_str}")
    
    try:
        response = execute_with_retry(api_call)
        return response
    except Exception as e:
        logger.error(f"Failed to list events: {e}", exc_info=True)
        raise


def list_events_incremental(
    calendar_service,
    calendar_id: str,
    sync_token: Optional[str] = None,
    fields: Optional[str] = None,
    max_results: int = 250,
) -> Dict[str, Any]:
    """
    List calendar events using incremental sync with sync tokens.
    
    This is much more efficient than fetching all events every time.
    Use sync_token=None for initial full sync, then use the returned
    nextSyncToken for subsequent incremental syncs.
    
    Args:
        calendar_service: Google Calendar API service instance
        calendar_id: Calendar ID
        sync_token: Sync token from previous sync (None for initial sync)
        fields: Fields to request (default: minimal set)
        max_results: Maximum number of results per page
    
    Returns:
        Events response with 'nextSyncToken' for next incremental sync
    """
    # Default fields for incremental sync
    if fields is None:
        fields = 'items(id,summary,start,end,status,updated),nextPageToken,nextSyncToken'
    
    def api_call():
        request_params = {
            'calendarId': calendar_id,
            'maxResults': max_results,
            'fields': fields,
        }
        
        if sync_token:
            request_params['syncToken'] = sync_token
        else:
            # Initial sync - need timeMin
            from django.utils import timezone as django_timezone
            time_min = django_timezone.now() - timedelta(days=30)  # Last 30 days
            request_params['timeMin'] = time_min.strftime('%Y-%m-%dT%H:%M:%SZ')
        
        return calendar_service.events().list(**request_params).execute()
    
    logger.info(f"Incremental sync: sync_token={'present' if sync_token else 'None (initial sync)'}")
    
    try:
        response = execute_with_retry(api_call)
        return response
    except Exception as e:
        # If sync token is invalid, need to do full sync
        if sync_token and 'Invalid sync token' in str(e):
            logger.warning("Invalid sync token, performing full sync")
            return list_events_incremental(calendar_service, calendar_id, sync_token=None, fields=fields, max_results=max_results)
        raise


def check_multiple_slots_freebusy(
    calendar_service,
    calendar_id: str,
    time_slots: List[Dict[str, datetime]],
    timezone: str = 'UTC',
) -> List[Dict[str, Any]]:
    """
    Check availability for multiple time slots efficiently using a single freeBusy call.
    
    This is much more efficient than checking each slot individually.
    
    Args:
        calendar_service: Google Calendar API service instance
        calendar_id: Calendar ID to check
        time_slots: List of {'start': datetime, 'end': datetime} dicts
        timezone: Timezone string (IANA format)
    
    Returns:
        List of availability results, one per slot
    """
    if not time_slots:
        return []
    
    # Find overall time range
    all_starts = [slot['start'] for slot in time_slots]
    all_ends = [slot['end'] for slot in time_slots]
    
    time_min = min(all_starts)
    time_max = max(all_ends)
    
    # Get freeBusy data for entir