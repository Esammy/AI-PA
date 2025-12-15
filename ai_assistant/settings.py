import os
from pathlib import Path
import environ
from datetime import timedelta
import logging

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
)

# Load environment variables
# Try multiple locations for .env file
env_file = BASE_DIR / '.env'
if not env_file.exists():
    # Try parent directory
    env_file = BASE_DIR.parent / '.env'

if env_file.exists():
    try:
        environ.Env.read_env(env_file, overwrite=True)
    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(f"Error reading .env file: {e}")
        # Try to manually load critical variables as fallback
        try:
            with open(env_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        key, value = line.split('=', 1)
                        key = key.strip()
                        value = value.strip().strip('"').strip("'")
                        if key.startswith('GOOGLE_OAUTH_'):
                            os.environ[key] = value
        except Exception as fallback_error:
            logger.error(f"Fallback .env parsing also failed: {fallback_error}")
else:
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(f".env file not found at {BASE_DIR / '.env'} or {BASE_DIR.parent / '.env'}")

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    raise ValueError('DJANGO_SECRET_KEY is not set in the .env file.')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env('DJANGO_DEBUG')
if not DEBUG:
    raise ValueError('DJANGO_DEBUG is not set in the .env file.')

PLATFORM_DOMAIN = env('PLATFORM_DOMAIN', default='localhost').strip().lstrip('.')
if not PLATFORM_DOMAIN:
    PLATFORM_DOMAIN = 'localhost'

MAIN_SITE_DOMAIN = env(
    'MAIN_SITE_DOMAIN',
    default=(
        PLATFORM_DOMAIN
        if PLATFORM_DOMAIN in {'localhost', '127.0.0.1'}
        else f"www.{PLATFORM_DOMAIN}"
    ),
).strip().lstrip('.')

TENANT_DEFAULT_PROTOCOL = env('TENANT_DEFAULT_PROTOCOL', default='https').strip() or 'https'
TENANT_SUBDOMAIN_PORT = env('TENANT_SUBDOMAIN_PORT', default='').strip()

RESERVED_SUBDOMAINS = env.list(
    'RESERVED_SUBDOMAINS',
    default=[
        'www',
        'api',
        'admin',
        'app',
        'dashboard',
        'login',
        'signup',
        'auth',
        'static',
        'media',
        'cdn',
        'mail',
        'email',
        'ftp',
        'ssh',
        'vpn',
        'test',
        'staging',
        'dev',
        'demo',
    ],
)

SUBDOMAIN_DEV_HOSTS = env.list('SUBDOMAIN_DEV_HOSTS', default=['localhost'])
MAIN_SITE_ADDITIONAL_HOSTS = env.list('MAIN_SITE_ADDITIONAL_HOSTS', default=[])

def _default_cookie_domain(domain: str) -> str | None:
    """Return cookie domain for subdomain sharing, or None for localhost."""
    if domain in {'localhost', '127.0.0.1', ''}:
        return None
    cleaned = domain.lstrip('.')
    return f".{cleaned}"


_default_allowed_hosts = ['localhost', '127.0.0.1']
for host in {PLATFORM_DOMAIN, MAIN_SITE_DOMAIN}:
    if host and host not in {'localhost', '127.0.0.1'}:
        _default_allowed_hosts.append(host)
        _default_allowed_hosts.append(f".{host}")
_default_allowed_hosts.extend(MAIN_SITE_ADDITIONAL_HOSTS)

raw_allowed_hosts = env.list('DJANGO_ALLOWED_HOSTS', default=_default_allowed_hosts)
ALLOWED_HOSTS = [
    host.strip()
    for host in raw_allowed_hosts
    if host and host.strip()
]
# remove duplicates but preserve order
seen_hosts = set()
deduped_hosts: list[str] = []
for host in ALLOWED_HOSTS:
    if host not in seen_hosts:
        deduped_hosts.append(host)
        seen_hosts.add(host)
ALLOWED_HOSTS = deduped_hosts


# Application definition

INSTALLED_APPS = [
    'rest_framework',
    'core',
    'auth_accounts',
    'tenancy',
    'llm',
    'agents',
    'services',
    'tools',
    'marketing',
    'meeting_minutes',
    'corsheaders',

    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware', 
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'tenancy.middleware.SubdomainTenantMiddleware',
    'core.middleware.WebAuthenticationMiddleware',  # Authenticate web requests from cookies
    'tenancy.middleware.TenantMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

CORS_ALLOWED_ORIGINS = [
         "http://localhost:3000",  # Next.js dev server
         "http://127.0.0.1:3000",
     ]

# Allow all localhost subdomains for development (tenant subdomains like acme.localhost:3000)
# In production, you should explicitly list allowed origins
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^http://.*\.localhost:3000$",  # Matches *.localhost:3000
    r"^http://.*\.127\.0\.0\.1:3000$",  # Matches *.127.0.0.1:3000
]

# Allow custom headers required by the frontend
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'x-tenant-subdomain',  # Custom header for tenant subdomain
]
     
CORS_ALLOW_CREDENTIALS = True

ROOT_URLCONF = 'ai_assistant.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],  # Project-level templates directory
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'ai_assistant.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases
# This should point to PostgreSQL (NOT Supabase database)
# Supabase is only used for authentication

DATABASES = {
    'default': env.db_url(
        'DATABASE_URL', 
        default='postgresql://postgres:postgres@localhost:5432/aipa_db'
    )
}

# Ensure we're using PostgreSQL
if DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql':
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(
        f"⚠️  Database engine is {DATABASES['default']['ENGINE']}, but PostgreSQL is required. "
        f"Please set DATABASE_URL to a PostgreSQL connection string."
    )

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        # Use Supabase JWT authentication
        'core.authentication.SupabaseJWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'slug_check': env('SLUG_CHECK_RATE', default='30/min'),
    },
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'django_cache_table',
        'OPTIONS': {
            'MAX_ENTRIES': 5000,
            'CULL_FREQUENCY': 3,
        }
    }
}

# Note: Run 'python manage.py createcachetable' to create the cache table
# For development, you can also use LocMemCache:
# 'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',

SESSION_COOKIE_DOMAIN = env('SESSION_COOKIE_DOMAIN', default=_default_cookie_domain(PLATFORM_DOMAIN))
CSRF_COOKIE_DOMAIN = env('CSRF_COOKIE_DOMAIN', default=_default_cookie_domain(PLATFORM_DOMAIN))

# Supabase Configuration
# Supabase is used ONLY for authentication (login, signup, JWT tokens, password reset)
# All business data (Tenants, Meetings, Bookings) stays in PostgreSQL via Django ORM

SUPABASE_URL = env('SUPABASE_URL')
SUPABASE_KEY = env('SUPABASE_KEY', default=env('SUPABASE_ANON_KEY', default=''))  # Support both names
SUPABASE_SERVICE_ROLE_KEY = env('SUPABASE_SERVICE_ROLE_KEY')

# Validate Supabase configuration
if not SUPABASE_URL:
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(
        "⚠️  SUPABASE_URL is not set. Supabase authentication will not work. "
        "Please set SUPABASE_URL in your .env file."
    )

if not SUPABASE_KEY:
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(
        "⚠️  SUPABASE_KEY (or SUPABASE_ANON_KEY) is not set. Supabase authentication will not work. "
        "Please set SUPABASE_KEY in your .env file."
    )

if not SUPABASE_SERVICE_ROLE_KEY:
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(
        "⚠️  SUPABASE_SERVICE_ROLE_KEY is not set. Admin operations (user updates, deletes) will not work. "
        "Please set SUPABASE_SERVICE_ROLE_KEY in your .env file."
    )

SUPABASE_CONFIG = {
    'url': SUPABASE_URL,
    'anon_key': SUPABASE_KEY,  # Use SUPABASE_KEY as anon_key
    'service_role_key': SUPABASE_SERVICE_ROLE_KEY,
    'jwt_audience': env('SUPABASE_JWT_AUDIENCE', default='authenticated'),
    'jwt_issuer': env('SUPABASE_JWT_ISSUER', default=f"{SUPABASE_URL}/auth/v1" if SUPABASE_URL else None),
    'tenant_claim': env('SUPABASE_TENANT_CLAIM', default='tenant_id'),
    'jwt_secret': env('SUPABASE_JWT_SECRET', default='').strip() or None,
    'jwks_cache_timeout': timedelta(hours=12).total_seconds(),
}

# LLM Provider Configuration
LLM_CONFIG = {
    'primary_provider': env('LLM_PRIMARY_PROVIDER', default='groq'),
    'fallback_providers': env.list('LLM_FALLBACK_PROVIDERS', default=['openai', 'mistral']),
    
    # Groq Configuration
    'groq_api_key': env('GROQ_API_KEY', default='').strip(),
    'groq_model': env('GROQ_MODEL', default='llama-3.1-8b-instant'),
    'groq_config': {
        'temperature': env.float('GROQ_TEMPERATURE', default=0.7),
        'max_tokens': env.int('GROQ_MAX_TOKENS', default=None) or None,
    },
    
    # OpenAI Configuration
    'openai_api_key': env('OPENAI_API_KEY', default=''),
    'openai_model': env('OPENAI_MODEL', default='gpt-4o-mini'),
    'openai_config': {
        'temperature': env.float('OPENAI_TEMPERATURE', default=0.7),
        'max_tokens': env.int('OPENAI_MAX_TOKENS', default=None) or None,
    },
    
    # Mistral Configuration
    'mistral_api_key': env('MISTRAL_API_KEY', default=''),
    'mistral_model': env('MISTRAL_MODEL', default='mistral-small-latest'),
    'mistral_config': {
        'temperature': env.float('MISTRAL_TEMPERATURE', default=0.7),
        'max_tokens': env.int('MISTRAL_MAX_TOKENS', default=None) or None,
    },
}

# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'

# Additional locations of static files
STATICFILES_DIRS = [
    BASE_DIR / 'static',  # Project-level static files (design system, etc.)
]

# Where static files are collected for production
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Email backend
if DEBUG:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# OAuth state settings
OAUTH_STATE_MAX_AGE_SECONDS = env.int('OAUTH_STATE_MAX_AGE_SECONDS', default=600)

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Google OAuth2 Configuration
# Try to get from environment, with fallback to os.environ (for manual parsing fallback)
GOOGLE_OAUTH_CLIENT_ID = (env('GOOGLE_OAUTH_CLIENT_ID', default=os.environ.get('GOOGLE_OAUTH_CLIENT_ID', '')) or '').strip()
GOOGLE_OAUTH_CLIENT_SECRET = (env('GOOGLE_OAUTH_CLIENT_SECRET', default=os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET', '')) or '').strip()
GOOGLE_OAUTH_REDIRECT_URI = (env('GOOGLE_OAUTH_REDIRECT_URI', default=os.environ.get('GOOGLE_OAUTH_REDIRECT_URI', 'http://localhost:8000/api/v1/services/calendar/google/callback/')) or 'http://localhost:8000/api/v1/services/calendar/google/callback/').strip()

# OAuth Redirect URL Whitelist (for security)
# URLs in this list are allowed as redirect_url in OAuth state parameter
# Empty list means all URLs are allowed (development only - not recommended for production)
OAUTH_REDIRECT_URL_WHITELIST = env.list('OAUTH_REDIRECT_URL_WHITELIST', default=[
    'http://localhost:3000',  # Development frontend
    'http://localhost:8000',  # Development backend
    # Add production URLs here
])

# Encrypted Model Fields Configuration
# django-encrypted-model-fields uses FIELD_ENCRYPTION_KEY setting
# Must be a Fernet key (32 url-safe base64-encoded bytes as a string)
# Generate a key: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
FIELD_ENCRYPTION_KEY = env('FIELD_ENCRYPTION_KEY', default='').strip()

if not FIELD_ENCRYPTION_KEY:
    if DEBUG:
        # Development mode: Use a fixed key for testing (DO NOT USE IN PRODUCTION)
        # This allows development without .env, but warns about the risk
        import base64
        # Fixed development key - predictable but consistent across restarts
        DEV_KEY_BASE = "dev_encryption_key_DO_NOT_USE_IN_PRODUCTION_"
        # Pad to 32 bytes and base64 encode to create valid Fernet key
        dev_key_bytes = (DEV_KEY_BASE + "=" * (32 - len(DEV_KEY_BASE)))[:32].encode()
        FIELD_ENCRYPTION_KEY = base64.urlsafe_b64encode(dev_key_bytes).decode('utf-8')
        
        logger = logging.getLogger(__name__)
        logger.warning(
            "⚠️  FIELD_ENCRYPTION_KEY not set - using FIXED development key. "
            "This key is consistent across restarts but is NOT SECURE. "
            "For production, generate a secure key with: "
            "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )
    else:
        # Production mode: MUST have encryption key set
        raise ValueError(
            "FIELD_ENCRYPTION_KEY is required in production! "
            "This key encrypts sensitive OAuth tokens and must be set in your .env file. "
            "Generate a secure key with: "
            "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\" "
            "Then add it to your .env file as: FIELD_ENCRYPTION_KEY=<your_generated_key>"
        )
else:
    # Validate the provided key format
    try:
        from cryptography.fernet import Fernet
        # Try to create a Fernet instance with the key to validate it
        Fernet(FIELD_ENCRYPTION_KEY.encode('utf-8'))
        logger = logging.getLogger(__name__)
        logger.info("✓ FIELD_ENCRYPTION_KEY validated successfully")
    except (ValueError, ImportError) as e:
        raise ValueError(
            f"FIELD_ENCRYPTION_KEY is invalid: {e}. "
            "The key must be a valid Fernet key (32 url-safe base64-encoded bytes). "
            "Generate a valid key with: "
            "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )

# Default timezone for new tenants (if not specified)
# Must be a valid IANA timezone identifier
DEFAULT_TIMEZONE = env('DEFAULT_TIMEZONE', default='UTC').strip()

# Validate default timezone
try:
    import pytz
    pytz.timezone(DEFAULT_TIMEZONE)
except (pytz.UnknownTimeZoneError, ImportError) as e:
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(f"Invalid DEFAULT_TIMEZONE '{DEFAULT_TIMEZONE}', using UTC. Error: {e}")
    DEFAULT_TIMEZONE = 'UTC'

# Log OAuth config status (only in debug mode)
if DEBUG:
    logger = logging.getLogger(__name__)
    logger.debug(f"Google OAuth Config - Client ID: {'SET' if GOOGLE_OAUTH_CLIENT_ID else 'NOT SET'}, Secret: {'SET' if GOOGLE_OAUTH_CLIENT_SECRET else 'NOT SET'}, Redirect: {GOOGLE_OAUTH_REDIRECT_URI}")
