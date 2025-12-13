# Cursor AI Setup: Supabase Auth + PostgreSQL Perfect Sync

## System Architecture Overview
```
┌─────────────────────┐
│   Supabase Auth     │  ← Handles: Login, Signup, JWT tokens, Password reset
│  (Authentication)   │
└──────────┬──────────┘
           │ user_id (UUID)
           ↓
┌─────────────────────┐
│   PostgreSQL DB     │  ← Handles: Tenants, Meetings, Bookings, All business logic
│   (Django Models)   │
└─────────────────────┘
```

---

## 🎯 TASK 1: Environment Configuration Check

**@Cursor: Verify and create these environment variables**

### Check `.env` file exists and contains:
```bash
# Supabase Configuration
SUPABASE_URL=https://your-project-id.supabase.co
SUPABASE_KEY=your-supabase-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key  # For admin operations

# PostgreSQL Configuration (Main Database)
DATABASE_URL=postgresql://user:password@localhost:5432/aipa_db
# OR if using separate variables:
DB_NAME=aipa_db
DB_USER=your_db_user
DB_PASSWORD=your_db_password
DB_HOST=localhost
DB_PORT=5432

# Django Configuration
SECRET_KEY=your-django-secret-key
DEBUG=True
PLATFORM_DOMAIN=localhost:8000
```

### Action Points:
- [ ] Create `.env` file if missing
- [ ] Add `.env` to `.gitignore`
- [ ] Verify Supabase URL format: `https://xxxxx.supabase.co`
- [ ] Get Supabase keys from: https://app.supabase.com/project/_/settings/api
- [ ] Test PostgreSQL connection is working

---

## 🎯 TASK 2: Django Settings Verification

**@Cursor: Check `settings.py` has proper configuration**

### Verify Database Settings:
```python
# This should point to PostgreSQL (NOT Supabase database)
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.getenv('DB_NAME', 'aipa_db'),
        'USER': os.getenv('DB_USER', 'postgres'),
        'PASSWORD': os.getenv('DB_PASSWORD'),
        'HOST': os.getenv('DB_HOST', 'localhost'),
        'PORT': os.getenv('DB_PORT', '5432'),
    }
}
```

### Verify Supabase Settings:
```python
# Should be loaded from .env
SUPABASE_URL = os.getenv('SUPABASE_URL')
SUPABASE_KEY = os.getenv('SUPABASE_KEY')
SUPABASE_SERVICE_ROLE_KEY = os.getenv('SUPABASE_SERVICE_ROLE_KEY')
```

### Action Points:
- [ ] Confirm `DATABASES` points to local PostgreSQL
- [ ] Confirm Supabase vars are loaded from environment
- [ ] Add validation to ensure they're not None
- [ ] Install required packages: `pip install supabase python-dotenv psycopg2-binary`

---

## 🎯 TASK 3: Supabase Client Setup Check

**@Cursor: Verify `core/supabase.py` is correctly configured**

### The file should look like:
```python
from supabase import create_client, Client
from django.conf import settings

_supabase_client = None

def get_supabase_client() -> Client:
    """
    Returns a singleton Supabase client for authentication only.
    Business data stays in PostgreSQL via Django ORM.
    """
    global _supabase_client
    
    if _supabase_client is None:
        if not settings.SUPABASE_URL or not settings.SUPABASE_KEY:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_KEY must be set in environment variables. "
                "Check your .env file."
            )
        _supabase_client = create_client(
            settings.SUPABASE_URL,
            settings.SUPABASE_KEY
        )
    
    return _supabase_client
```

### Action Points:
- [ ] Create `core/supabase.py` if missing
- [ ] Add proper error handling for missing credentials
- [ ] Test import: `from core.supabase import get_supabase_client`

---

## 🎯 TASK 4: Data Sync Rules - CRITICAL

**@Cursor: Ensure this sync pattern is followed everywhere**

### Rule 1: User Creation Flow
```
1. User signs up → Supabase Auth creates auth user
2. Get user.id (UUID) from Supabase response
3. Create Tenant in PostgreSQL (Django model)
4. Create TenantUser in PostgreSQL linking auth_user_id to Tenant
```

**Check:** `auth_accounts/views.py` → `SignUpView.post()`
- [ ] Creates Tenant BEFORE Supabase signup
- [ ] Stores tenant_id in Supabase user metadata
- [ ] Creates TenantUser AFTER Supabase signup
- [ ] Uses `@transaction.atomic` for PostgreSQL operations

### Rule 2: User Login Flow
```
1. User logs in → Supabase Auth validates credentials
2. Returns JWT token with user.id
3. Django queries PostgreSQL to get TenantUser by auth_user_id
4. Returns tenant_slug for redirect
```

**Check:** `auth_accounts/views.py` → `SignInView.post()`
- [ ] Calls `supabase.auth.sign_in_with_password()`
- [ ] Extracts user.id from response
- [ ] Queries TenantUser with auth_user_id
- [ ] Returns tenant_slug in response

### Rule 3: JWT Token Validation
```
1. Request comes with Bearer token
2. Django middleware validates token with Supabase
3. Extracts user.id from JWT
4. Queries PostgreSQL for permissions/tenant
```

**Check:** Middleware exists for JWT validation
- [ ] `core/middleware.py` or `core/authentication.py`
- [ ] Validates JWT signature with Supabase
- [ ] Attaches user claims to `request.user`

---

## 🎯 TASK 5: Database Models Verification

**@Cursor: Verify these models exist and have correct fields**

### Check `tenancy/models.py`:

#### Tenant Model:
```python
class Tenant(models.Model):
    external_id = models.UUIDField(unique=True, default=uuid.uuid4)  # Stored in Supabase metadata
    slug = models.SlugField(unique=True, max_length=63)
    name = models.CharField(max_length=255)
    primary_contact_email = models.EmailField()
    # ... other fields
```

#### TenantUser Model (THE SYNC BRIDGE):
```python
class TenantUser(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    auth_user_id = models.UUIDField(unique=True)  # ← LINKS to Supabase user.id
    email = models.EmailField()
    full_name = models.CharField(max_length=255, blank=True)
    role = models.CharField(max_length=20)  # OWNER, ADMIN, MEMBER
    is_active = models.BooleanField(default=True)
    # ... other fields
```

### Action Points:
- [ ] Confirm `TenantUser.auth_user_id` exists and is UUID type
- [ ] Confirm it has `unique=True` constraint
- [ ] Run migrations: `python manage.py makemigrations && python manage.py migrate`

---

## 🎯 TASK 6: Critical Sync Points to Verify

**@Cursor: Check these specific locations for sync consistency**

### Location 1: `SignUpView` in `auth_accounts/views.py`
```python
# MUST FOLLOW THIS ORDER:
# 1. Create Tenant
tenant = Tenant.objects.create(...)

# 2. Add tenant_id to metadata
user_metadata['tenant_id'] = str(tenant.external_id)

# 3. Create Supabase user with metadata
response = supabase.auth.sign_up({
    'email': email,
    'password': password,
    'options': {'data': user_metadata}
})

# 4. Create TenantUser linking them
TenantUser.objects.create(
    tenant=tenant,
    auth_user_id=uuid.UUID(response.user.id),  # ← THE SYNC LINK
    email=email,
    role=TenantUser.ROLE_OWNER
)
```

### Location 2: `SignInView` in `auth_accounts/views.py`
```python
# Get auth response from Supabase
res = supabase.auth.sign_in_with_password(...)

# Query PostgreSQL using Supabase user.id
auth_user_id = uuid.UUID(res.user.id)
tenant_user = TenantUser.objects.filter(
    auth_user_id=auth_user_id
).select_related('tenant').first()

# Return tenant info for redirect
return Response({
    'access_token': ...,
    'tenant_slug': tenant_user.tenant.slug if tenant_user else None
})
```

### Location 3: Authentication Middleware
```python
# Extract user.id from JWT
user_id = jwt_payload['sub']  # or jwt_payload['user_id']

# Query PostgreSQL for user's tenant
tenant_user = TenantUser.objects.get(auth_user_id=user_id)
request.tenant = tenant_user.tenant
request.tenant_user = tenant_user
```

### Action Points:
- [ ] SignUpView creates all records in correct order
- [ ] SignInView queries TenantUser by auth_user_id
- [ ] Middleware attaches tenant to request
- [ ] All UUID conversions are handled properly

---

## 🎯 TASK 7: Testing Checklist

**@Cursor: Create and run these tests**

### Test 1: Signup Flow
```bash
# Test signup creates both Supabase user AND PostgreSQL records
curl -X POST http://localhost:8000/api/v1/auth/signup/ \
  -H "Content-Type: application/json" \
  -d '{
    "email": "test@example.com",
    "password": "test123456",
    "full_name": "Test User",
    "desired_slug": "testuser"
  }'

# Verify:
# 1. Check Supabase dashboard for new user
# 2. Check PostgreSQL: SELECT * FROM tenancy_tenant;
# 3. Check PostgreSQL: SELECT * FROM tenancy_tenantuser;
```

### Test 2: Login Flow
```bash
# Test login returns tenant_slug
curl -X POST http://localhost:8000/api/v1/auth/signin/ \
  -H "Content-Type: application/json" \
  -d '{
    "email": "test@example.com",
    "password": "test123456"
  }'

# Should return: tenant_slug in response
```

### Test 3: Data Consistency
```python
# In Django shell: python manage.py shell
from tenancy.models import TenantUser
from core.supabase import get_supabase_client

# Get a TenantUser
tu = TenantUser.objects.first()
print(f"PostgreSQL auth_user_id: {tu.auth_user_id}")

# Get Supabase user
supabase = get_supabase_client()
# (Need to use admin API with service role key)
# user = supabase.auth.admin.get_user(str(tu.auth_user_id))
# print(f"Supabase user.id: {user.id}")
```

### Action Points:
- [ ] Signup creates records in both systems
- [ ] Login queries both systems correctly
- [ ] auth_user_id matches between systems
- [ ] No orphaned records in either system

---

## 🎯 TASK 8: Common Sync Issues to Fix

**@Cursor: Check and fix these common problems**

### Issue 1: UUID String Conversion
```python
# ❌ WRONG
auth_user_id = response.user.id  # This is a string

# ✅ CORRECT
auth_user_id = uuid.UUID(response.user.id)
```

### Issue 2: Metadata Not Synced
```python
# ❌ WRONG - tenant_id not in Supabase metadata
response = supabase.auth.sign_up({'email': email, 'password': password})

# ✅ CORRECT - tenant_id in metadata for JWT
response = supabase.auth.sign_up({
    'email': email,
    'password': password,
    'options': {'data': {'tenant_id': str(tenant.external_id)}}
})
```

### Issue 3: Missing Error Handling
```python
# ❌ WRONG - No error handling
res = supabase.auth.sign_in_with_password(credentials)

# ✅ CORRECT - Proper error handling
try:
    res = supabase.auth.sign_in_with_password(credentials)
except Exception as e:
    if 'getaddrinfo' in str(e):
        return Response({
            'error': 'Supabase connection failed. Check SUPABASE_URL.'
        }, status=503)
    elif 'Invalid login credentials' in str(e):
        return Response({'error': 'Invalid email or password'}, status=401)
```

### Action Points:
- [ ] All UUID conversions use `uuid.UUID()`
- [ ] Metadata includes tenant_id
- [ ] Error handling for connection failures
- [ ] Error handling for invalid credentials

---

## 🎯 TASK 9: Deployment Readiness

**@Cursor: Prepare for production deployment**

### Environment Variables for Production:
```bash
# Production .env
SUPABASE_URL=https://your-prod-project.supabase.co
SUPABASE_KEY=your-prod-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-prod-service-key

DATABASE_URL=postgresql://user:pass@prod-db-host:5432/aipa_prod
SECRET_KEY=strong-random-production-key
DEBUG=False
ALLOWED_HOSTS=yourdomain.com,*.yourdomain.com
PLATFORM_DOMAIN=yourdomain.com
```

### Security Checklist:
- [ ] Never commit `.env` file
- [ ] Use different Supabase projects for dev/prod
- [ ] Use strong SECRET_KEY in production
- [ ] Enable RLS (Row Level Security) in Supabase if using Supabase DB
- [ ] PostgreSQL has proper user permissions
- [ ] SSL enabled for PostgreSQL in production

---

## 🎯 TASK 10: Final Validation Commands

**@Cursor: Run these commands to verify everything works**

```bash
# 1. Check environment variables are loaded
python manage.py shell -c "from django.conf import settings; print(f'Supabase URL: {settings.SUPABASE_URL}'); print(f'DB Name: {settings.DATABASES[\"default\"][\"NAME\"]}')"

# 2. Test Supabase connection
python manage.py shell -c "from core.supabase import get_supabase_client; client = get_supabase_client(); print('Supabase connected!')"

# 3. Test PostgreSQL connection
python manage.py dbshell

# 4. Run migrations
python manage.py makemigrations
python manage.py migrate

# 5. Create test user
python manage.py shell
>>> from django.contrib.auth import get_user_model
>>> from tenancy.models import Tenant, TenantUser
>>> # Check if tables exist
>>> print(Tenant.objects.count())
>>> print(TenantUser.objects.count())

# 6. Test signup endpoint
curl -X POST http://localhost:8000/api/v1/auth/signup/ \
  -H "Content-Type: application/json" \
  -d '{"email": "cursor-test@example.com", "password": "test123456", "desired_slug": "cursortest"}'

# 7. Test login endpoint
curl -X POST http://localhost:8000/api/v1/auth/signin/ \
  -H "Content-Type: application/json" \
  -d '{"email": "cursor-test@example.com", "password": "test123456"}'
```

---

## 📋 Quick Reference: Data Flow

```
USER SIGNUP:
1. POST /api/v1/auth/signup/
2. Django creates Tenant in PostgreSQL
3. Django calls Supabase Auth to create user (with tenant_id in metadata)
4. Django creates TenantUser in PostgreSQL (with auth_user_id from Supabase)
5. Response includes: tenant_slug, booking_url, boss_url

USER LOGIN:
1. POST /api/v1/auth/signin/
2. Django calls Supabase Auth to validate credentials
3. Supabase returns JWT token with user.id
4. Django queries PostgreSQL TenantUser by auth_user_id
5. Response includes: access_token, refresh_token, tenant_slug

AUTHENTICATED REQUEST:
1. Request includes: Authorization: Bearer <access_token>
2. Middleware validates JWT with Supabase
3. Middleware extracts user.id from JWT
4. Middleware queries PostgreSQL for TenantUser
5. Request proceeds with request.tenant and request.tenant_user attached
```

---

## 🚨 Red Flags to Watch For

**@Cursor: Alert if you see any of these:**

1. ❌ Code trying to store business data in Supabase database
2. ❌ Auth logic in PostgreSQL (should be in Supabase)
3. ❌ Missing `auth_user_id` field in TenantUser
4. ❌ `auth_user_id` not being set during signup
5. ❌ Login not querying TenantUser table
6. ❌ JWT validation not happening in middleware
7. ❌ String UUIDs instead of proper UUID objects
8. ❌ Missing transaction.atomic in signup flow
9. ❌ Hardcoded Supabase credentials instead of env vars
10. ❌ No error handling for Supabase connection failures

---

## ✅ Success Criteria

**System is properly synced when:**

- [ ] User can signup and both Supabase + PostgreSQL records are created
- [ ] User can login and JWT token is returned
- [ ] TenantUser.auth_user_id matches Supabase user.id
- [ ] Login returns correct tenant_slug from PostgreSQL
- [ ] Authenticated requests can access tenant data
- [ ] No orphaned users in either system
- [ ] Environment variables are properly configured
- [ ] All migrations are applied
- [ ] Tests pass for signup/login flows
- [ ] Error messages are clear when config is wrong

---

**@Cursor: Use this guide as a checklist. Work through each TASK sequentially and mark items as complete. Flag any issues you encounter.**