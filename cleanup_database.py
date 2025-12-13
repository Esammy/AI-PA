"""
Quick script to clean up test data from the database.

Run this with: python manage.py shell < cleanup_database.py
Or copy-paste the commands into Django shell.
"""
import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ai_assistant.settings')
django.setup()

from django.contrib.auth import get_user_model
from tenancy.models import Tenant, TenantUser
from django.db import transaction

User = get_user_model()

print("=" * 60)
print("DATABASE CLEANUP")
print("=" * 60)

# Show current state
total_users = User.objects.count()
total_tenants = Tenant.objects.count()
total_tenant_users = TenantUser.objects.count()

print(f"\nCurrent state:")
print(f"  Django Users: {total_users}")
print(f"  Tenants: {total_tenants}")
print(f"  TenantUsers: {total_tenant_users}")

# Show users
print("\nUsers:")
for user in User.objects.all():
    tenant_count = TenantUser.objects.filter(user=user).count()
    print(f"  - {user.email} (ID: {user.id}, Tenants: {tenant_count})")

# Show tenants
print("\nTenants:")
for tenant in Tenant.objects.all():
    user_count = TenantUser.objects.filter(tenant=tenant).count()
    print(f"  - {tenant.slug} ({tenant.name}, Users: {user_count})")

# Ask for confirmation
print("\n" + "=" * 60)
response = input("Delete all test data? (yes/no): ").strip().lower()

if response == 'yes':
    with transaction.atomic():
        # Delete in correct order (respecting foreign keys)
        TenantUser.objects.all().delete()
        Tenant.objects.all().delete()
        User.objects.all().delete()
    
    print("\n✓ All data deleted successfully!")
    print(f"  Users: {User.objects.count()}")
    print(f"  Tenants: {Tenant.objects.count()}")
    print(f"  TenantUsers: {TenantUser.objects.count()}")
else:
    print("\nCleanup cancelled.")



