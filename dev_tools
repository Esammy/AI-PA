"""
Comprehensive cleanup script to delete all tenant data from the database.

This script will:
1. Delete all TenantUser records (links between Supabase users and tenants)
2. Delete all Tenant records (which will cascade delete all related data)
3. Optionally delete Django User records (if any exist)

WARNING: This will delete ALL tenant data. Make sure you've backed up if needed.

Usage (PowerShell):
    python manage.py shell
    >>> exec(open('cleanup_all_tenants.py', encoding='utf-8').read())
    
Usage (Bash/Linux):
    python manage.py shell < cleanup_all_tenants.py
    
Usage (Direct execution):
    python cleanup_all_tenants.py
"""

from django.contrib.auth import get_user_model
from tenancy.models import Tenant, TenantUser
from django.db import transaction
from django.db.models import Count

User = get_user_model()

def cleanup_all_tenants():
    """Delete all tenant-related data from the database."""
    
    print("=" * 70)
    print("COMPREHENSIVE TENANT CLEANUP")
    print("=" * 70)
    print()
    
    # Count existing records
    tenant_count = Tenant.objects.count()
    tenant_user_count = TenantUser.objects.count()
    django_user_count = User.objects.count()
    
    print("Current database state:")
    print(f"  Tenants: {tenant_count}")
    print(f"  TenantUsers: {tenant_user_count}")
    print(f"  Django Users: {django_user_count}")
    print()
    
    if tenant_count == 0 and tenant_user_count == 0:
        print("✓ Database is already clean. No tenants to delete.")
        return
    
    # Show tenant details
    if tenant_count > 0:
        print("Tenants to be deleted:")
        for tenant in Tenant.objects.all():
            user_count = TenantUser.objects.filter(tenant=tenant).count()
            print(f"  - {tenant.slug} ({tenant.name}) - {user_count} user(s)")
        print()
    
    # Confirm deletion
    print("=" * 70)
    response = input("⚠️  WARNING: This will delete ALL tenant data. Continue? (yes/no): ").strip().lower()
    
    if response != 'yes':
        print("Cleanup cancelled.")
        return
    
    print()
    print("Deleting tenant data...")
    
    try:
        with transaction.atomic():
            # Delete TenantUsers first (they reference Tenant)
            deleted_users_count = TenantUser.objects.all().delete()[0]
            print(f"  ✓ Deleted {deleted_users_count} TenantUser record(s)")
            
            # Delete Tenants (this will cascade delete all related data)
            # Related models with CASCADE delete:
            # - MeetingRecording, Transcription, MeetingMinutes
            # - AgentConfig, CapabilityPolicy
            # - ServiceConnection
            # - Contact
            # - And any other TenantAwareModel subclasses
            deleted_tenants_count = Tenant.objects.all().delete()[0]
            print(f"  ✓ Deleted {deleted_tenants_count} Tenant record(s)")
            
            # Optionally delete Django Users (if you want a complete cleanup)
            # Uncomment the next lines if you want to delete Django users too
            # deleted_django_users = User.objects.all().delete()[0]
            # print(f"  ✓ Deleted {deleted_django_users} Django User record(s)")
        
        print()
        print("=" * 70)
        print("✓ CLEANUP COMPLETE!")
        print("=" * 70)
        print()
        print("Final state:")
        print(f"  Tenants: {Tenant.objects.count()}")
        print(f"  TenantUsers: {TenantUser.objects.count()}")
        print(f"  Django Users: {User.objects.count()}")
        print()
        print("You can now sign up a new user and create a fresh tenant.")
        print()
        print("NOTE: Supabase users are NOT deleted by this script.")
        print("      If you deleted users from Supabase dashboard, you're all set.")
        print("      Otherwise, you may want to delete them manually from Supabase.")
        
    except Exception as e:
        print()
        print("=" * 70)
        print("❌ ERROR during cleanup:")
        print(f"   {str(e)}")
        print("=" * 70)
        print()
        print("The transaction was rolled back. No data was deleted.")
        raise

# Run cleanup when script is executed
if __name__ == '__main__':
    import os
    import sys
    import django
    
    # Setup Django if running directly
    if 'DJANGO_SETTINGS_MODULE' not in os.environ:
        # Try to find manage.py and set up Django
        script_dir = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, script_dir)
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ai_assistant.settings')
        django.setup()
    
    cleanup_all_tenants()
else:
    # If imported/executed in shell, run immediately
    cleanup_all_tenants()

