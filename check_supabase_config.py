#!/usr/bin/env python
"""
Quick diagnostic script to check Supabase configuration.
Run this to verify your .env file is set up correctly.
"""
import os
import sys
from pathlib import Path

# Add project to path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

# Set up Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ai_assistant.settings')

import django
django.setup()

from django.conf import settings

print("=" * 60)
print("Supabase Configuration Check")
print("=" * 60)
print()

# Check SUPABASE_URL
supabase_url = settings.SUPABASE_CONFIG.get('url')
if supabase_url:
    print(f"✓ SUPABASE_URL: {supabase_url}")
    if not supabase_url.startswith('http'):
        print(f"  ⚠️  WARNING: URL doesn't start with http:// or https://")
    elif 'supabase.co' not in supabase_url:
        print(f"  ⚠️  WARNING: URL doesn't contain 'supabase.co' - is this correct?")
else:
    print("✗ SUPABASE_URL: NOT SET")
    print("  Please set SUPABASE_URL in your .env file")

print()

# Check SUPABASE_KEY
supabase_key = settings.SUPABASE_CONFIG.get('anon_key')
if supabase_key:
    key_preview = supabase_key[:20] + "..." if len(supabase_key) > 20 else supabase_key
    print(f"✓ SUPABASE_KEY: {key_preview} ({len(supabase_key)} chars)")
else:
    print("✗ SUPABASE_KEY: NOT SET")
    print("  Please set SUPABASE_KEY (or SUPABASE_ANON_KEY) in your .env file")

print()

# Check SUPABASE_SERVICE_ROLE_KEY
service_key = settings.SUPABASE_CONFIG.get('service_role_key')
if service_key:
    key_preview = service_key[:20] + "..." if len(service_key) > 20 else service_key
    print(f"✓ SUPABASE_SERVICE_ROLE_KEY: {key_preview} ({len(service_key)} chars)")
else:
    print("✗ SUPABASE_SERVICE_ROLE_KEY: NOT SET")
    print("  Admin operations (user updates, deletes) will not work")

print()
print("=" * 60)

# Try to create client
if supabase_url and supabase_key:
    print("\nTesting Supabase connection...")
    try:
        from core.supabase import get_supabase_client
        client = get_supabase_client()
        print("✓ Successfully connected to Supabase!")
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        print("\nTroubleshooting:")
        print("1. Check your .env file exists in the ai_assistant directory")
        print("2. Verify SUPABASE_URL format: https://your-project-id.supabase.co")
        print("3. Verify SUPABASE_KEY is the correct anon key from Supabase dashboard")
        print("4. Check your internet connection")
        print("5. Verify your Supabase project is active (not paused)")
else:
    print("\n⚠️  Cannot test connection - missing required configuration")

print()

