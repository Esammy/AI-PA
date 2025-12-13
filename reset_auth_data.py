#!/usr/bin/env python
"""
Reset authentication data - deletes all Tenant and TenantUser records.
Use this to start fresh after fixing sync issues.

WARNING: This will delete ALL tenant data from PostgreSQL.
Supabase users will remain (you may want to delete them manually from Supabase dashboard).

Usage:
    python manage.py shell < reset_auth_data.py
    OR
    python reset_auth_data.py
"""
import os
import sys
import django

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ai_assistant.settings')
django.setup()

from tenancy.models import Tenant, TenantUser
from django.db import transaction

def reset_auth_data():
    """Delete all Tenant and TenantUser records."""
    print("=" * 60)
    print("RESET AUTHENTICATION DATA")
    print("=" * 60)
    print()
    
    # Count records
    tenant_count = Tenant.objects.count()
    tenant_user_count = TenantUser.objects.count()
    
    print(f"Found:")
    print(f"  - Tenants: {tenant_count}")
    print(f"  - TenantUsers: {tenant_user_count}")
    print()
    
    if tenant_count == 0 and tenant_user_count == 0:
        print("No records to delete. Database is already clean.")
        return
    
    # Confirm deletion
    response = input("Are you sure you want to delete ALL tenant data? (yes/no): ")
    if response.lower() != 'yes':
        print("Cancelled.")
        return
    
    print()
    print("Deleting records...")
    
    with transaction.atomic():
        # Delete TenantUsers first (they have foreign key to Tenant)
        deleted_users = TenantUser.objects.all().delete()
        print(f"  ✓ Deleted {deleted_users[0]} TenantUser(s)")
        
        # Delete Tenants
        deleted_tenants = Tenant.objects.all().delete()
        print(f"  ✓ Deleted {deleted_tenants[0]} Tenant(s)")
    
    print()
    print("=" * 60)
    print("✓ Cleanup complete!")
    print("=" * 60)
    print()
    print("Next steps:")
    print("1. Optionally delete Supabase users from: https://app.supabase.com")
    print("2. Sign up again to create fresh records with proper sync")
    print()

if __name__ == '__main__':
    reset_auth_data()

