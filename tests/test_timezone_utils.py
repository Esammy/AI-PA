"""
Unit tests for timezone utilities.
"""
from datetime import datetime

import pytz
from django.test import TestCase
from django.utils import timezone

from core.timezone_utils import (
    get_timezone,
    make_aware,
    convert_to_timezone,
    convert_to_utc,
    now_in_timezone,
    format_datetime,
    handle_dst_transition,
    to_rfc3339,
    from_rfc3339,
    is_dst,
)


class TimezoneUtilsTestCase(TestCase):
    """Test cases for timezone utility functions."""
    
    def test_get_timezone_valid_string(self):
        """Test getting timezone from valid string."""
        tz = get_timezone("America/New_York")
        self.assertEqual(tz.zone, "America/New_York")
        
        tz_la = get_timezone("America/Los_Angeles")
        self.assertEqual(tz_la.zone, "America/Los_Angeles")
    
    def test_get_timezone_alias(self):
        """Test timezone aliases."""
        tz_pst = get_timezone("PST")
        self.assertEqual(tz_pst.zone, "America/Los_Angeles")
        
        tz_est = get_timezone("EST")
        self.assertEqual(tz_est.zone, "America/New_York")
    
    def test_get_timezone_default(self):
        """Test default timezone when no string provided."""
        tz = get_timezone()
        self.assertIsNotNone(tz)
        # Should return a valid timezone (UTC or settings.TIME_ZONE)
        self.assertIsInstance(tz, pytz.tzinfo.BaseTzInfo)
    
    def test_get_timezone_invalid_string(self):
        """Test that invalid timezone returns default (UTC)."""
        tz = get_timezone("Invalid/Timezone")
        # Should fallback to UTC
        self.assertEqual(tz, pytz.UTC)
    
    def test_make_aware_naive_datetime(self):
        """Test making naive datetime aware."""
        naive_dt = datetime(2025, 11, 17, 12, 0, 0)
        tz_ny = pytz.timezone("America/New_York")
        
        aware_dt = make_aware(naive_dt, tz_ny)
        
        self.assertTrue(timezone.is_aware(aware_dt))
        self.assertEqual(aware_dt.tzinfo.zone, "America/New_York")
    
    def test_make_aware_already_aware(self):
        """Test that already aware datetime is returned unchanged."""
        aware_dt = timezone.now()
        result = make_aware(aware_dt)
        
        self.assertEqual(result, aware_dt)
    
    def test_convert_to_timezone(self):
        """Test converting datetime to different timezone."""
        # Create UTC datetime
        utc_dt = datetime(2025, 11, 17, 17, 0, 0, tzinfo=pytz.UTC)
        
        # Convert to New York time
        tz_ny = pytz.timezone("America/New_York")
        ny_dt = convert_to_timezone(utc_dt, tz_ny)
        
        self.assertEqual(ny_dt.tzinfo.zone, "America/New_York")
        # 5 PM UTC should be 12 PM EST (or 1 PM EDT depending on DST)
        self.assertIn(ny_dt.hour, [12, 13])
    
    def test_convert_to_utc(self):
        """Test converting datetime to UTC."""
        # Create New York datetime
        tz_ny = pytz.timezone("America/New_York")
        ny_dt = tz_ny.localize(datetime(2025, 11, 17, 12, 0, 0))
        
        # Convert to UTC
        utc_dt = convert_to_utc(ny_dt)
        
        self.assertEqual(utc_dt.tzinfo, pytz.UTC)
        # 12 PM EST should be 5 PM UTC (or 4 PM if EDT)
        self.assertIn(utc_dt.hour, [16, 17])
    
    def test_now_in_timezone(self):
        """Test getting current time in specific timezone."""
        tz_ny = pytz.timezone("America/New_York")
        now_ny = now_in_timezone(tz_ny)
        
        self.assertTrue(timezone.is_aware(now_ny))
        self.assertEqual(now_ny.tzinfo.zone, "America/New_York")
    
    def test_format_datetime(self):
        """Test datetime formatting."""
        tz_ny = pytz.timezone("America/New_York")
        dt = tz_ny.localize(datetime(2025, 11, 17, 14, 30, 0))
        
        formatted = format_datetime(dt, "%Y-%m-%d %H:%M")
        
        self.assertEqual(formatted, "2025-11-17 14:30")
    
    def test_handle_dst_transition_spring_forward(self):
        """Test handling spring forward DST transition."""
        # March 9, 2025, 2:30 AM doesn't exist (spring forward)
        tz_ny = pytz.timezone("America/New_York")
        naive_dt = datetime(2025, 3, 9, 2, 30, 0)
        
        # Should handle gracefully
        aware_dt = handle_dst_transition(naive_dt, tz_ny)
        
        self.assertTrue(timezone.is_aware(aware_dt))
        # Time should be adjusted
        self.assertIsNotNone(aware_dt)
    
    def test_handle_dst_transition_fall_back(self):
        """Test handling fall back DST transition."""
        # November 2, 2025, 1:30 AM is ambiguous (fall back)
        tz_ny = pytz.timezone("America/New_York")
        naive_dt = datetime(2025, 11, 2, 1, 30, 0)
        
        # Should handle gracefully
        aware_dt = handle_dst_transition(naive_dt, tz_ny)
        
        self.assertTrue(timezone.is_aware(aware_dt))
        self.assertIsNotNone(aware_dt)
    
    def test_to_rfc3339(self):
        """Test RFC3339 formatting for Google Calendar API."""
        dt = datetime(2025, 11, 17, 17, 0, 0, tzinfo=pytz.UTC)
        
        rfc_string = to_rfc3339(dt)
        
        self.assertEqual(rfc_string, "2025-11-17T17:00:00Z")
        self.assertTrue(rfc_string.endswith("Z"))
        self.assertIn("T", rfc_string)
    
    def test_from_rfc3339(self):
        """Test parsing RFC3339 datetime."""
        rfc_string = "2025-11-17T17:00:00Z"
        
        dt = from_rfc3339(rfc_string)
        
        self.assertTrue(timezone.is_aware(dt))
        self.assertEqual(dt.year, 2025)
        self.assertEqual(dt.month, 11)
        self.assertEqual(dt.day, 17)
        self.assertEqual(dt.hour, 17)
    
    def test_is_dst_during_daylight_time(self):
        """Test DST detection during daylight time."""
        # July is definitely daylight time in New York
        tz_ny = pytz.timezone("America/New_York")
        dt = tz_ny.localize(datetime(2025, 7, 15, 12, 0, 0))
        
        self.assertTrue(is_dst(dt))
    
    def test_is_dst_during_standard_time(self):
        """Test DST detection during standard time."""
        # January is definitely standard time in New York
        tz_ny = pytz.timezone("America/New_York")
        dt = tz_ny.localize(datetime(2025, 1, 15, 12, 0, 0))
        
        self.assertFalse(is_dst(dt))
    
    def test_rfc3339_roundtrip(self):
        """Test that RFC3339 conversion is reversible."""
        original_dt = datetime(2025, 11, 17, 17, 30, 45, tzinfo=pytz.UTC)
        
        # Convert to RFC3339 and back
        rfc_string = to_rfc3339(original_dt)
        parsed_dt = from_rfc3339(rfc_string)
        
        # Should be equal (within seconds precision)
        self.assertEqual(original_dt.replace(microsecond=0), parsed_dt.replace(microsecond=0))

