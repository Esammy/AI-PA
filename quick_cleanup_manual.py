# Quick manual cleanup - Copy and paste this entire block into Django shell

from tenancy.models import Tenant, TenantUser
from django.db import transaction

print("=" * 70)
print("QUICK CLEANUP")
print("=" * 70)

tenant_count = Tenant.objects.count()
tenant_user_count = TenantUser.objects.count()

print(f"\nCurrent state:")
print(f"  Tenants: {tenant_count}")
print(f"  TenantUsers: {tenant_user_count}")

if tenant_count == 0 and tenant_user_count == 0:
    print("\n✓ Database is already clean!")
else:
    print("\n⚠️  About to delete ALL tenant data!")
    response = input("Type 'yes' to confirm: ").strip().lower()
    
    if response == 'yes':
        with transaction.atomic():
            deleted_users = TenantUser.objects.all().delete()[0]
            deleted_tenants = Tenant.objects.all().delete()[0]
            print(f"\n✓ Deleted {deleted_users} TenantUser(s)")
            print(f"✓ Deleted {deleted_tenants} Tenant(s)")
            print("\n✓ Cleanup complete!")
    else:
        print("\nCleanup cancelled.")

