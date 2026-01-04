"""
Quick cleanup script - deletes all users, tenants, and tenant_users.

Run: python manage.py shell
Then copy-paste the code below.
"""

from django.contrib.auth import get_user_model
from tenancy.models import Tenant, TenantUser
from django.db import transaction

User = get_user_model()

print("=" * 60)
print("CLEANING UP DATABASE")
print("=" * 60)

# Show what exists
print(f"\nBefore cleanup:")
print(f"  Users: {User.objects.count()}")
print(f"  Tenants: {Tenant.objects.count()}")
print(f"  TenantUsers: {TenantUser.objects.count()}")

# Delete everything
with transaction.atomic():
    TenantUser.objects.all().delete()
    Tenant.objects.all().delete()
    User.objects.all().delete()

print(f"\nAfter cleanup:")
print(f"  Users: {User.objects.count()}")
print(f"  Tenants: {Tenant.objects.count()}")
print(f"  TenantUsers: {TenantUser.objects.count()}")

print("\n✓ Database cleaned! You can now sign up fresh.")



