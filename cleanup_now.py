# Copy and paste this into Django shell

from django.contrib.auth import get_user_model
from tenancy.models import Tenant, TenantUser
from django.db import transaction

User = get_user_model()

print("Cleaning up database...")

with transaction.atomic():
    TenantUser.objects.all().delete()
    Tenant.objects.all().delete()
    User.objects.all().delete()

print("✓ All data deleted!")
print(f"Users remaining: {User.objects.count()}")
print(f"Tenants remaining: {Tenant.objects.count()}")
print(f"TenantUsers remaining: {TenantUser.objects.count()}")



