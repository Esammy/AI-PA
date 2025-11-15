"""
Quick test to check if OAuth config is loaded.
Run: python manage.py shell
Then: from services.test_oauth_config import check_config; check_config()
"""
from django.conf import settings

def check_config():
    """Check Google OAuth configuration."""
    print("=" * 60)
    print("Google OAuth Configuration Test")
    print("=" * 60)
    
    client_id = getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '')
    client_secret = getattr(settings, 'GOOGLE_OAUTH_CLIENT_SECRET', '')
    redirect_uri = getattr(settings, 'GOOGLE_OAUTH_REDIRECT_URI', '')
    
    print(f"\nClient ID: {'✅ SET' if client_id else '❌ NOT SET'}")
    if client_id:
        print(f"  Value: {client_id[:30]}...")
        print(f"  Length: {len(client_id)}")
        print(f"  Stripped length: {len(client_id.strip())}")
    
    print(f"\nClient Secret: {'✅ SET' if client_secret else '❌ NOT SET'}")
    if client_secret:
        print(f"  Value: {client_secret[:15]}...")
        print(f"  Length: {len(client_secret)}")
        print(f"  Stripped length: {len(client_secret.strip())}")
    
    print(f"\nRedirect URI: {'✅ SET' if redirect_uri else '❌ NOT SET'}")
    if redirect_uri:
        print(f"  Value: {redirect_uri}")
    
    print("\n" + "=" * 60)
    
    if all([client_id, client_secret, redirect_uri]):
        print("✅ All credentials are loaded!")
        return True
    else:
        print("❌ Some credentials are missing!")
        print("\nTroubleshooting:")
        print("1. Check your .env file is in: ai_assistant/.env")
        print("2. Make sure lines have NO leading spaces/tabs:")
        print("   ✅ GOOGLE_OAUTH_CLIENT_ID=value")
        print("   ❌    GOOGLE_OAUTH_CLIENT_ID=value  (has spaces)")
        print("3. Remove any quotes around values")
        print("4. Make sure there are no duplicate entries")
        print("5. Restart the server after editing .env")
        return False

