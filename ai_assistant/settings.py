import os
import re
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
# Check if DJANGO_DEBUG is explicitly set in environment (not just using default)
if 'DJANGO_DEBUG' not in os.environ:
    raise ValueError('DJANGO_DEBUG is not set in the .env file.')
DEBUG = env('DJANGO_DEBUG')

# Production security settings (only when DEBUG=False)
if not DEBUG:
    SECURE_SSL_REDIRECT = False # make true when ssl is ready
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
    SECURE_HSTS_SECONDS = 0 #31536000  # 1 year make it 31536000 when ssl is ready
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False # make true when ssl is ready 
    SECURE_HSTS_PRELOAD = False # make true when ssl is ready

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

# Add production hosts when not in DEBUG mode
if not DEBUG:
    # EC2 instance IPs
    _default_allowed_hosts.extend(['44.200.17.84', '172.31.6.138'])
    # Vercel domain from environment variable
    vercel_domain = env('VERCEL_DOMAIN', default='').strip()
    if vercel_domain:
        _default_allowed_hosts.append(vercel_domain)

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
    'drf_spectacular',  # API documentation
    'channels',  # Django Channels for WebSocket support
    'core',
    'auth_accounts',
    'tenancy',
    'llm',
    'agents',
    'services',
    'tools',
    'marketing',
    'meeting_transcription',  # Meeting transcription app
    'corsheaders',

    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

MIDDLEWARE = [
    'core.request_tracking.RequestIDMiddleware',  # Add request ID first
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

# CORS settings - conditional based on DEBUG mode
if DEBUG:
    # Development CORS settings
    CORS_ALLOWED_ORIGINS = [
        "http://localhost:3000",  # Next.js dev server
        "http://127.0.0.1:3000",
    ]
    CORS_ALLOWED_ORIGIN_REGEXES = [
        r"^http://.*\.localhost:3000$",  # Matches *.localhost:3000
        r"^http://.*\.127\.0\.0\.1:3000$",  # Matches *.127.0.0.1:3000
    ]
else:
    # Production CORS settings
    vercel_domain = env('VERCEL_DOMAIN', default='').strip()
    production_origins = []
    if vercel_domain:
        production_origins.append(f"https://{vercel_domain}")
    CORS_ALLOWED_ORIGINS = production_origins
    # Only this project's Vercel preview deployments. Matching every
    # *.vercel.app origin (with CORS_ALLOW_CREDENTIALS) let any third-party
    # Vercel app make credentialed, readable requests to this API.
    CORS_ALLOWED_ORIGIN_REGEXES = []
    vercel_project = env('VERCEL_PROJECT_NAME', default='').strip()
    if vercel_project:
        CORS_ALLOWED_ORIGIN_REGEXES.append(
            rf"^https://{re.escape(vercel_project)}(-[a-z0-9-]+)?\.vercel\.app$"
        )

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
    'default': {
        **env.db_url(
            'DATABASE_URL', 
            default='postgresql://postgres:postgres@localhost:5432/aipa_db'
        ),
        'CONN_MAX_AGE': 600,  # Connection pooling: reuse connections for 10 minutes
        'CONN_HEALTH_CHECKS': True,  # Check connection health before reuse
        'OPTIONS': {
            'connect_timeout': 10,  # 10 second connection timeout
            'options': '-c statement_timeout=30000',  # 30 second query timeout
        },
    }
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
        # Use AllowAny by default - views must explicitly set IsAuthenticated if needed
        'rest_framework.permissions.AllowAny',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'slug_check': env('SLUG_CHECK_RATE', default='30/min'),
    },
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# API Documentation Settings
SPECTACULAR_SETTINGS = {
    'TITLE': 'AI Personal Assistant API',
    'DESCRIPTION': 'Multi-tenant AI Personal Assistant Platform for intelligent meeting scheduling and calendar management',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'SCHEMA_PATH_PREFIX': r'/api/v[0-9]',
    'SERVERS': [
        {'url': 'http://localhost:8000', 'description': 'Development server'},
    ],
}

# Add production server URL when not in DEBUG mode
if not DEBUG:
    SPECTACULAR_SETTINGS['SERVERS'].append(
        {'url': 'https://44.200.17.84', 'description': 'Production server'}
    )

CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': env('REDIS_URL', default='redis://127.0.0.1:6379/1'),
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'SOCKET_CONNECT_TIMEOUT': 5,
            'SOCKET_TIMEOUT': 5,
            'CONNECTION_POOL_KWARGS': {
                'max_connections': 50,
                'retry_on_timeout': True,
            },
            'COMPRESSOR': 'django_redis.compressors.zlib.ZlibCompressor',
            'IGNORE_EXCEPTIONS': True,  # Don't crash if Redis is down
        },
        'KEY_PREFIX': 'aipa',
        'TIMEOUT': 300,  # 5 minutes default
    }
}

# Note: Ensure Redis is running: redis-server
# For development without Redis, set REDIS_URL='' to fall back to LocMemCache
if not env('REDIS_URL', default=''):
    logger = logging.getLogger(__name__)
    logger.warning("Redis not configured, falling back to LocMemCache")
    CACHES['default'] = {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'unique-snowflake',
    }

# Celery: broker from CELERY_BROKER_URL or derive from REDIS_URL with DB 2
import re
_redis_url = env('REDIS_URL', default='redis://127.0.0.1:6379/1').strip()
_celery_broker_default = re.sub(r'/\d+$', '/2', _redis_url) if _redis_url else 'redis://127.0.0.1:6379/2'
CELERY_BROKER_URL = env('CELERY_BROKER_URL', default=_celery_broker_default).strip() or _celery_broker_default
CELERY_RESULT_BACKEND = env('CELERY_RESULT_BACKEND', default='').strip() or None
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'UTC'

# Cookie domain configuration: prefer explicit PRODUCTION_COOKIE_DOMAIN when provided
logger = logging.getLogger(__name__)
COOKIE_DOMAIN_OVERRIDE = env('PRODUCTION_COOKIE_DOMAIN', default='').strip() or None
if COOKIE_DOMAIN_OVERRIDE:
    SESSION_COOKIE_DOMAIN = COOKIE_DOMAIN_OVERRIDE
    CSRF_COOKIE_DOMAIN = COOKIE_DOMAIN_OVERRIDE
else:
    SESSION_COOKIE_DOMAIN = env('SESSION_COOKIE_DOMAIN', default=_default_cookie_domain(PLATFORM_DOMAIN))
    CSRF_COOKIE_DOMAIN = env('CSRF_COOKIE_DOMAIN', default=_default_cookie_domain(PLATFORM_DOMAIN))

# Allow overriding secure cookie behaviour via env (useful for staging behind HTTPS termination)
# An empty SECURE_COOKIES= in .env casts to False; treat empty as "unset".
_secure_cookies_raw = env('SECURE_COOKIES', default='').strip()
SECURE_COOKIES = (not DEBUG) if not _secure_cookies_raw else env.bool('SECURE_COOKIES')
# Ensure secure cookie flags are always defined to avoid NameError in DEBUG
# - Defaults to SECURE_COOKIES (typically False in DEBUG, True in production unless overridden)
SESSION_COOKIE_SECURE = bool(SECURE_COOKIES)
CSRF_COOKIE_SECURE = bool(SECURE_COOKIES)

logger.info(
    f"Cookie config: SESSION_COOKIE_DOMAIN={SESSION_COOKIE_DOMAIN!r} CSRF_COOKIE_DOMAIN={CSRF_COOKIE_DOMAIN!r} SESSION_COOKIE_SECURE={SESSION_COOKIE_SECURE!r}"
)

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
    'jwt_issuer': env('SUPABASE_JWT_ISSUER', default='').strip() or (f"{SUPABASE_URL}/auth/v1" if SUPABASE_URL else None),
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

# AssemblyAI Configuration
ASSEMBLYAI_API_KEY = env('ASSEMBLYAI_API_KEY', default='').strip()

# Django Channels Configuration
ASGI_APPLICATION = 'ai_assistant.asgi.application'

# Channel Layers - use Redis in production, InMemory in development
if DEBUG:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels.layers.InMemoryChannelLayer',  # Use InMemory for development
        },
    }
else:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {
                "hosts": [env('CHANNEL_REDIS_URL', default=re.sub(r'/\d+$', '/3', _redis_url) if _redis_url else 'redis://127.0.0.1:6379/3')],
                "capacity": 1500,
                "expiry": 10,
            },
        },
    }

# WebSocket Token Configuration
WS_TOKEN_SECRET = env('WS_TOKEN_SECRET', default=SECRET_KEY)
WS_TOKEN_LIFETIME_SECONDS = env.int('WS_TOKEN_LIFETIME_SECONDS', default=120)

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

# Media files (user uploads) - use /media/ so urlpatterns do not catch /ws/ or other paths
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Email backend - use SMTP in production, console in development
if DEBUG:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_HOST = env('EMAIL_HOST', default='smtp.gmail.com')
    EMAIL_PORT = env.int('EMAIL_PORT', default=587)
    EMAIL_USE_TLS = True
    EMAIL_HOST_USER = env('EMAIL_HOST_USER', default='')
    EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')

# OAuth state settings
OAUTH_STATE_MAX_AGE_SECONDS = env.int('OAUTH_STATE_MAX_AGE_SECONDS', default=600)

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Google OAuth2 Configuration
# Try to get from environment, with fallback to os.environ (for manual parsing fallback)
GOOGLE_OAUTH_CLIENT_ID = (env('GOOGLE_OAUTH_CLIENT_ID', default=os.environ.get('GOOGLE_OAUTH_CLIENT_ID', '')) or '').strip()
GOOGLE_OAUTH_CLIENT_SECRET = (env('GOOGLE_OAUTH_CLIENT_SECRET', default=os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET', '')) or '').strip()

# Google OAuth Redirect URI - production vs development
if DEBUG:
    GOOGLE_OAUTH_REDIRECT_URI = (env('GOOGLE_OAUTH_REDIRECT_URI', default=os.environ.get('GOOGLE_OAUTH_REDIRECT_URI', 'http://localhost:8000/api/v1/services/calendar/google/callback/')) or 'http://localhost:8000/api/v1/services/calendar/google/callback/').strip()
else:
    GOOGLE_OAUTH_REDIRECT_URI = (env('GOOGLE_OAUTH_REDIRECT_URI', default='https://44.200.17.84/api/v1/services/calendar/google/callback/')).strip()

# Microsoft Outlook OAuth2 (Graph API)
OUTLOOK_CLIENT_ID = (env('OUTLOOK_CLIENT_ID', default=os.environ.get('OUTLOOK_CLIENT_ID', '')) or '').strip()
OUTLOOK_CLIENT_SECRET = (env('OUTLOOK_CLIENT_SECRET', default=os.environ.get('OUTLOOK_CLIENT_SECRET', '')) or '').strip()
OUTLOOK_REDIRECT_URI = (env('OUTLOOK_REDIRECT_URI', default=os.environ.get('OUTLOOK_REDIRECT_URI', 'http://localhost:8000/api/v1/services/calendar/outlook/callback/')) or 'http://localhost:8000/api/v1/services/calendar/outlook/callback/').strip()

# OAuth Redirect URL Whitelist (for security)
# URLs in this list are allowed as redirect_url in OAuth state parameter
if DEBUG:
    OAUTH_REDIRECT_URL_WHITELIST = env.list('OAUTH_REDIRECT_URL_WHITELIST', default=[
        'http://localhost:3000',  # Development frontend
        'http://localhost:8000',  # Development backend
    ])
else:
    # Production OAuth redirect URLs
    vercel_domain = env('VERCEL_DOMAIN', default='').strip()
    production_whitelist = [
        'https://44.200.17.84',  # EC2 IP
    ]
    if vercel_domain:
        production_whitelist.append(f'https://{vercel_domain}')
    OAUTH_REDIRECT_URL_WHITELIST = env.list('OAUTH_REDIRECT_URL_WHITELIST', default=production_whitelist)

# Twilio Configuration
TWILIO_ACCOUNT_SID = env('TWILIO_ACCOUNT_SID', default='').strip()
TWILIO_AUTH_TOKEN = env('TWILIO_AUTH_TOKEN', default='').strip()
TWILIO_WHATSAPP_FROM = env('TWILIO_WHATSAPP_FROM', default='whatsapp:+14155238886').strip()
# Optional: valid HTTPS URL to override account default StatusCallback (avoids 21609 when account has "none")
TWILIO_STATUS_CALLBACK = env('TWILIO_STATUS_CALLBACK', default='').strip() or None
# Set to False only for local testing without Twilio.
TWILIO_VALIDATE_SIGNATURE = env.bool('TWILIO_VALIDATE_SIGNATURE', default=True)

# Number of reverse proxies in front of Django that append to X-Forwarded-For
# (e.g. 1 behind nginx/ALB). 0 = use REMOTE_ADDR only.
TRUSTED_PROXY_COUNT = env.int('TRUSTED_PROXY_COUNT', default=0)
# Behind a TLS-terminating proxy, trust its X-Forwarded-Proto so
# request.is_secure()/build_absolute_uri() report https. Otherwise the URL used
# for Twilio signature validation is http:// and valid webhooks are rejected.
if TRUSTED_PROXY_COUNT:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Encrypted Model Fields Configuration
# django-encrypted-model-fields uses FIELD_ENCRYPTION_KEY setting
# Must be a Fernet key (32 url-safe base64-encoded bytes as a string)
# Generate a key: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
FIELD_ENCRYPTION_KEY = env('FIELD_ENCRYPTION_KEY', default='').strip()

if not FIELD_ENCRYPTION_KEY:
    if DEBUG:
        # Development mode: Generate a random key per session (forces proper configuration)
        # This ensures developers MUST set a proper key in .env for data to persist
        import base64
        import secrets
        random_key = secrets.token_bytes(32)
        FIELD_ENCRYPTION_KEY = base64.urlsafe_b64encode(random_key).decode('utf-8')
        
        logger = logging.getLogger(__name__)
        logger.critical(
            "\n" + "="*80 + "\n"
            "⚠️  CRITICAL: Using RANDOM encryption key for development!\n"
            "⚠️  Encrypted data will NOT persist across server restarts!\n"
            "⚠️  To fix: Add FIELD_ENCRYPTION_KEY to your .env file\n"
            "\n"
            "Generate a secure key:\n"
            "  python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"\n"
            "\n"
            "Then add to .env:\n"
            f"  FIELD_ENCRYPTION_KEY={FIELD_ENCRYPTION_KEY}\n"
            "="*80 + "\n"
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

# Structured Logging Configuration
# Check if python-json-logger is available
try:
    import pythonjsonlogger
    _json_logging_available = True
except ImportError:
    _json_logging_available = False

# Create logs directory if it doesn't exist
(BASE_DIR / 'logs').mkdir(exist_ok=True)

# Build formatters based on available packages
_formatters = {
    'verbose': {
        'format': '[{request_id}] {levelname} {asctime} {name} {message}',
        'style': '{',
    },
    'simple': {
        'format': '[{request_id}] {levelname} {message}',
        'style': '{',
    },
}

# Add JSON formatter only if available
if _json_logging_available:
    _formatters['json'] = {
        '()': 'pythonjsonlogger.jsonlogger.JsonFormatter',
        'format': '%(asctime)s %(name)s %(levelname)s %(message)s %(pathname)s %(lineno)d',
    }

# Determine which formatter to use for files
_file_formatter = 'json' if _json_logging_available else 'verbose'
_console_formatter = 'verbose'  # Always use verbose for console (easier to read)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': _formatters,
    'filters': {
        'require_debug_true': {
            '()': 'django.utils.log.RequireDebugTrue',
        },
        'require_debug_false': {
            '()': 'django.utils.log.RequireDebugFalse',
        },
        'request_id': {
            '()': 'core.request_tracking.RequestIDLogFilter',
        },
    },
    'handlers': {
        'console': {
            'level': 'INFO',
            'class': 'logging.StreamHandler',
            'formatter': _console_formatter,
            'filters': ['request_id'],
        },
        'console_debug': {
            'level': 'DEBUG',
            'filters': ['require_debug_true', 'request_id'],
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
        'file': {
            'level': 'INFO',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': BASE_DIR / 'logs' / 'app.log',
            'maxBytes': 1024 * 1024 * 10,  # 10 MB
            'backupCount': 5,
            'formatter': _file_formatter,
            # Required: the 'verbose' fallback formatter uses {request_id}.
            'filters': ['request_id'],
        },
        'error_file': {
            'level': 'ERROR',
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': BASE_DIR / 'logs' / 'error.log',
            'maxBytes': 1024 * 1024 * 10,  # 10 MB
            'backupCount': 5,
            'formatter': _file_formatter,
            # Required: the 'verbose' fallback formatter uses {request_id}.
            'filters': ['request_id'],
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console', 'error_file'],
            'level': 'ERROR',
            'propagate': False,
        },
        'django.db.backends': {
            'handlers': ['file'],
            'level': 'DEBUG' if DEBUG else 'INFO',
            'propagate': False,
        },
        'agents': {
            'handlers': ['console', 'file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'tenancy': {
            'handlers': ['console', 'file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'auth_accounts': {
            'handlers': ['console', 'file', 'error_file'],
            'level': 'INFO',
            'propagate': False,
        },
        'services': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'core': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'agents.langgraph': {
            'handlers': ['console', 'file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'dashboard': {
            'handlers': ['console', 'file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'llm': {
            'handlers': ['console', 'file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'httpx': {
            'handlers': ['file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'twilio': {
            'handlers': ['file'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
    'root': {
        'handlers': ['console', 'file'],
        'level': 'INFO',
    },
}

# Log if JSON logging is not available
if not _json_logging_available:
    import sys
    print("⚠️  python-json-logger not installed. Using verbose logging instead.", file=sys.stderr)
    print("   Install with: pip install python-json-logger", file=sys.stderr)

# Log OAuth config status (only in debug mode)
if DEBUG:
    logger = logging.getLogger(__name__)
    logger.debug(f"Google OAuth Config - Client ID: {'SET' if GOOGLE_OAUTH_CLIENT_ID else 'NOT SET'}, Secret: {'SET' if GOOGLE_OAUTH_CLIENT_SECRET else 'NOT SET'}, Redirect: {GOOGLE_OAUTH_REDIRECT_URI}")
