# Tenant Isolation Architecture

## Overview

This system implements **multi-tenancy** where every API request is automatically scoped to a specific tenant (customer account). This ensures complete data isolation between different customers.

## How It Works

### 1. User Signup Flow

When a user signs up through `/api/v1/auth/signup/`:

1. **Supabase Auth** creates the user account
2. **Django Backend** automatically:
   - Creates a new `Tenant` record in the database
   - Stores the tenant's `external_id` (UUID) in Supabase user metadata
   - Creates a `TenantUser` record linking the Supabase user to the tenant
   - Sets the user as the tenant's owner

**Result**: Every user belongs to exactly one tenant, and the tenant_id is stored in their Supabase profile.

### 2. Authentication Flow

When a user makes an authenticated API request:

1. **SupabaseJWTAuthentication** (DRF authentication class):
   - Extracts the JWT token from `Authorization: Bearer <token>` header
   - Validates the token signature using Supabase's public keys
   - Decodes the JWT payload
   - Extracts `tenant_id` from the user's metadata (stored in JWT claims)
   - Sets `request.tenant_id` on the request object
   - Creates a `SupabaseUser` object with the claims

2. **TenantMiddleware** (Django middleware):
   - Runs after authentication
   - Reads `request.tenant_id` from the authenticated request
   - Looks up the `Tenant` object in the database using `external_id`
   - Validates the tenant is active
   - Sets `request.tenant` with the full Tenant model instance
   - Links the tenant to `request.user.tenant` for convenience

**Result**: Every authenticated request has `request.tenant` available, ensuring all database queries can be scoped.

### 3. Using Tenant Isolation in Views

In any DRF view, you automatically have access to the tenant:

```python
from rest_framework.views import APIView
from rest_framework.response import Response

class MyView(APIView):
    def get(self, request):
        # Access the tenant object
        tenant = request.tenant
        
        # All tenant-aware models have a .for_tenant() helper
        contacts = Contact.objects.for_tenant(tenant).all()
        
        # Or use the tenant directly in filters
        events = CalendarEvent.objects.filter(tenant=tenant)
        
        return Response({'tenant': tenant.name, 'contacts': contacts})
```

### 4. Database Query Scoping

All models that inherit from `TenantAwareModel` automatically:

- Have a `tenant` ForeignKey field
- Include a custom manager with `.for_tenant(tenant)` method
- Are automatically isolated by tenant

**Example**:
```python
# Get all contacts for the current tenant
contacts = Contact.objects.for_tenant(request.tenant).all()

# Create a new contact (tenant is automatically set)
contact = Contact.objects.create(
    tenant=request.tenant,  # Required!
    email="user@example.com",
    first_name="John"
)
```

## Security Guarantees

1. **Automatic Isolation**: Every query is scoped to the tenant from the JWT
2. **No Cross-Tenant Access**: Users cannot access data from other tenants
3. **Tenant Validation**: Middleware ensures tenant exists and is active
4. **JWT-Based**: Tenant ID comes from the authenticated user's token, cannot be spoofed

## Tenant Creation

Tenants are created automatically during signup. The signup endpoint:

1. Creates Supabase auth user
2. Creates Tenant record with unique `external_id` (UUID)
3. Stores `tenant_id` in Supabase user metadata
4. Creates TenantUser record linking them together
5. Returns the session token (which includes tenant_id in metadata)

## Important Notes

- **Never expose tenant_id in URLs or query parameters** - it comes from the JWT
- **Always use `request.tenant`** - don't try to extract tenant_id manually
- **All tenant-aware models require `tenant=request.tenant`** when creating records
- **The middleware runs on every request** - it's fast because it uses database lookups with indexes

## Error Cases

- **Tenant not found**: `PermissionDenied` - "Tenant not registered"
- **Tenant inactive**: `PermissionDenied` - "Tenant is inactive"
- **No tenant_id in JWT**: `request.tenant = None` (for unauthenticated requests like admin)

