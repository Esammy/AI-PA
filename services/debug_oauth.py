"""
Debug script to check Google OAuth configuration.
Run this to verify your .env file is being loaded correctly.
"""
import os
import sys
import django

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ai_assistant.settings')
django.setup()

from django.conf import settings

print("=" * 60)
print("Google OAuth Configuration Check")
print("=" * 60)
print(f"\nBASE_DIR: {settings.BASE_DIR}")
print(f".env file location: {settings.BASE_DIR / '.env'}")
print(f".env file exists: {(settings.BASE_DIR / '.env').exists()}")

print("\n" + "-" * 60)
print("Environment Variables:")
print("-" * 60)

client_id = getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '')
client_secret = getattr(settings, 'GOOGLE_OAUTH_CLIENT_SECRET', '')
redirect_uri = getattr(settings, 'GOOGLE_OAUTH_REDIRECT_URI', '')

print(f"GOOGLE_OAUTH_CLIENT_ID: {'SET' if client_id else 'NOT SET'}")
if client_id:
    print(f"  Value: {client_id[:20]}...{client_id[-10:] if len(client_id) > 30 else ''}")
    print(f"  Length: {len(client_id)}")
else:
    print("  Value: (empty)")

print(f"\nGOOGLE_OAUTH_CLIENT_SECRET: {'SET' if client_secret else 'NOT SET'}")
if client_secret:
    print(f"  Value: {client_secret[:10]}...{client_secret[-5:] if len(client_secret) > 15 else ''}")
    print(f"  Length: {len(client_secret)}")
else:
    print("  Value: (empty)")

print(f"\nGOOGLE_OAUTH_REDIRECT_URI: {'SET' if redirect_uri else 'NOT SET'}")
if redirect_uri:
    print(f"  Value: {redirect_uri}")
else:
    print("  Value: (empty)")

print("\n" + "-" * 60)
print("Status:")
print("-" * 60)

if all([client_id, client_secret, redirect_uri]):
    print("✅ All Google OAuth credentials are configured!")
else:
    missing = []
    if not client_id:
        missing.append('GOOGLE_OAUTH_CLIENT_ID')
    if not client_secret:
        missing.append('GOOGLE_OAUTH_CLIENT_SECRET')
    if not redirect_uri:
        missing.append('GOOGLE_OAUTH_REDIRECT_URI')
    print(f"❌ Missing: {', '.join(missing)}")
    print("\nPlease check your .env file and ensure:")
    print("1. The .env file is in the correct location (ai_assistant/.env)")
    print("2. The variables are set without quotes:")
    print("   GOOGLE_OAUTH_CLIENT_ID=your_client_id_here")
    print("   GOOGLE_OAUTH_CLIENT_SECRET=your_client_secret_here")
    print("   GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8000/api/v1/services/calendar/google/callback/")
    print("3. You've restarted the Django server after adding them")

print("=" * 60)

