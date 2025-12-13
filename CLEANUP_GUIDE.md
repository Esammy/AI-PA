# Database Cleanup Guide

## Quick Cleanup (Recommended)

### Option 1: Delete Specific User by Email

```bash
python manage.py shell
```

Then in the shell:
```python
from django.contrib.auth import get_user_model
from tenancy.models import Tenant, TenantUser
from django.db import transaction

User = get_user_model()
email = "your-email@example.com"  # Change this!

# Find and delete
user = User.objects.get(email=email)
tenant_users = TenantUser.objects.filter(user=user)
tenants = Tenant.objects.filter(id__in=tenant_users.values_list('tenant_id', flat=True))

with transaction.atomic():
    tenant_users.delete()
    tenants.delete()
    user.delete()

print(f"✓ Deleted {email} and all associated data")
```

### Option 2: Delete All Test Data

```bash
python manage.py shell
```

Then in the shell:
```python
from django.contrib.auth import get_user_model
from tenancy.models import Tenant, TenantUser
from django.db import transaction

User = get_user_model()

# Show what will be deleted
print(f"Users: {User.objects.count()}")
print(f"Tenants: {Tenant.objects.count()}")
print(f"TenantUsers: {TenantUser.objects.count()}")

# Delete everything
with transaction.atomic():
    TenantUser.objects.all().delete()
    Tenant.objects.all().delete()
    User.objects.all().delete()

print("✓ All data deleted!")
```

### Option 3: Use the Script

```bash
python manage.py shell < cleanup_database.py
```

## Check What Exists First

```bash
python manage.py shell
```

```python
from django.contrib.auth import get_user_model
from tenancy.models import Tenant, TenantUser

User = get_user_model()

# List all users
for user in User.objects.all():
    print(f"User: {user.email} (ID: {user.id})")
    tenant_users = TenantUser.objects.filter(user=user)
    for tu in tenant_users:
        print(f"  - Tenant: {tu.tenant.slug}")

# List all tenants
for tenant in Tenant.objects.all():
    users = TenantUser.objects.filter(tenant=tenant)
    print(f"Tenant: {tenant.slug} ({tenant.name}) - {users.count()} users")
```

## Delete Orphaned Records

If you have tenants without users:

```python
from tenancy.models import Tenant, TenantUser

# Find orphaned tenants
orphaned_tenants = Tenant.objects.filter(
    id__in=Tenant.objects.exclude(
        id__in=TenantUser.objects.values_list('tenant_id', flat=True)
    ).values_list('id', flat=True)
)

print(f"Found {orphaned_tenants.count()} orphaned tenants")
orphaned_tenants.delete()
```

## After Cleanup

After cleaning up, you can:
1. Try signing up again with a fresh email
2. Or use the same email if you deleted that user

The system will now use Django auth (no Supabase dependency), so signup should work without DNS errors!



