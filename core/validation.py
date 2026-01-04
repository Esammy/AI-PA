"""
Environment variable validation for startup checks.

This module ensures all required environment variables are set before the application starts.
It provides clear error messages when configuration is missing or invalid.
"""
import logging
import sys
from typing import Dict, List, Tuple

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)


class ConfigurationValidator:
    """
    Validates application configuration on startup.
    
    Checks for:
    - Required environment variables
    - Valid encryption keys
    - OAuth credentials
    - Database configuration
    """
    
    @staticmethod
    def validate_all() -> Tuple[bool, List[str]]:
        """
        Validate all configuration requirements.
        
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []
        
        # Run all validation checks
        errors.extend(ConfigurationValidator._validate_django_settings())
        errors.extend(ConfigurationValidator._validate_database())
        errors.extend(ConfigurationValidator._validate_supabase())
        errors.extend(ConfigurationValidator._validate_encryption())
        errors.extend(ConfigurationValidator._validate_llm_providers())
        
        # OAuth is optional, just warn
        oauth_errors = ConfigurationValidator._validate_oauth()
        if oauth_errors:
            for error in oauth_errors:
                logger.warning(f"OAuth configuration issue: {error}")
        
        is_valid = len(errors) == 0
        return is_valid, errors
    
    @staticmethod
    def _validate_django_settings() -> List[str]:
        """Validate core Django settings."""
        errors = []
        
        # SECRET_KEY
        secret_key = getattr(settings, 'SECRET_KEY', '')
        if not secret_key:
            errors.append("DJANGO_SECRET_KEY is not set")
        elif len(secret_key) < 50:
            errors.append("DJANGO_SECRET_KEY is too short (should be at least 50 characters)")
        
        # DEBUG
        try:
            debug = settings.DEBUG
            if not isinstance(debug, bool):
                errors.append("DJANGO_DEBUG must be a boolean (True/False)")
        except AttributeError:
            errors.append("DJANGO_DEBUG is not set")
        
        # ALLOWED_HOSTS
        allowed_hosts = getattr(settings, 'ALLOWED_HOSTS', [])
        if not settings.DEBUG and (not allowed_hosts or allowed_hosts == ['*']):
            errors.append(
                "ALLOWED_HOSTS must be set to specific domains in production "
                "(currently set to ['*'] or empty)"
            )
        
        return errors
    
    @staticmethod
    def _validate_database() -> List[str]:
        """Validate database configuration."""
        errors = []
        
        try:
            databases = settings.DATABASES
            if not databases or 'default' not in databases:
                errors.append("DATABASE_URL is not configured")
            else:
                default_db = databases.get('default', {})
                if not default_db.get('NAME'):
                    errors.append("Database NAME is not set")
        except AttributeError:
            errors.append("DATABASES setting is missing")
        
        return errors
    
    @staticmethod
    def _validate_supabase() -> List[str]:
        """Validate Supabase configuration."""
        errors = []
        
        supabase_config = getattr(settings, 'SUPABASE_CONFIG', {})
        
        required_keys = ['url', 'anon_key', 'service_role_key']
        for key in required_keys:
            value = supabase_config.get(key, '')
            if not value:
                env_var = f"SUPABASE_{key.upper()}"
                errors.append(f"{env_var} is not set")
        
        # Validate URL format
        supabase_url = supabase_config.get('url', '')
        if supabase_url and not supabase_url.startswith('https://'):
            errors.append("SUPABASE_URL must start with https://")
        
        return errors
    
    @staticmethod
    def _validate_encryption() -> List[str]:
        """Validate encryption key configuration."""
        errors = []
        
        encryption_key = getattr(settings, 'FIELD_ENCRYPTION_KEY', '')
        
        if not encryption_key:
            if not settings.DEBUG:
                errors.append(
                    "FIELD_ENCRYPTION_KEY is required in production. "
                    "Generate with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
                )
        else:
            # Validate key format
            try:
                from cryptography.fernet import Fernet
                Fernet(encryption_key.encode('utf-8'))
            except Exception as e:
                errors.append(
                    f"FIELD_ENCRYPTION_KEY is invalid: {e}. "
                    "Must be a valid Fernet key (32 url-safe base64-encoded bytes)"
                )
        
        return errors
    
    @staticmethod
    def _validate_llm_providers() -> List[str]:
        """Validate LLM provider configuration."""
        errors = []
        
        llm_config = getattr(settings, 'LLM_CONFIG', {})
        primary_provider = llm_config.get('primary_provider', '')
        
        if not primary_provider:
            errors.append("LLM_PRIMARY_PROVIDER is not set")
            return errors
        
        # Check if at least one provider has an API key
        groq_key = llm_config.get('groq_api_key', '').strip()
        openai_key = llm_config.get('openai_api_key', '').strip()
        mistral_key = llm_config.get('mistral_api_key', '').strip()
        
        has_any_key = any([groq_key, openai_key, mistral_key])
        
        if not has_any_key:
            errors.append(
                "At least one LLM provider API key is required "
                "(GROQ_API_KEY, OPENAI_API_KEY, or MISTRAL_API_KEY)"
            )
        
        # Check if primary provider has a key
        primary_key_map = {
            'groq': groq_key,
            'openai': openai_key,
            'mistral': mistral_key,
        }
        
        primary_key = primary_key_map.get(primary_provider, '')
        if not primary_key:
            errors.append(
                f"Primary LLM provider '{primary_provider}' does not have an API key set. "
                f"Set {primary_provider.upper()}_API_KEY in your environment."
            )
        
        return errors
    
    @staticmethod
    def _validate_oauth() -> List[str]:
        """
        Validate OAuth configuration (optional - warnings only).
        
        Returns:
            List of warning messages (not critical errors)
        """
        warnings = []
        
        # Google OAuth (optional for calendar integration)
        google_client_id = getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '').strip()
        google_client_secret = getattr(settings, 'GOOGLE_OAUTH_CLIENT_SECRET', '').strip()
        google_redirect_uri = getattr(settings, 'GOOGLE_OAUTH_REDIRECT_URI', '').strip()
        
        if not all([google_client_id, google_client_secret, google_redirect_uri]):
            warnings.append(
                "Google OAuth credentials not fully configured. "
                "Calendar integration will not work. "
                "Set GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET, and GOOGLE_OAUTH_REDIRECT_URI."
            )
        
        # OAuth redirect URL whitelist
        whitelist = getattr(settings, 'OAUTH_REDIRECT_URL_WHITELIST', [])
        if not whitelist:
            warnings.append(
                "OAUTH_REDIRECT_URL_WHITELIST is empty. "
                "This allows all redirect URLs (insecure). "
                "Set whitelist in production for security."
            )
        
        return warnings
    
    @staticmethod
    def validate_and_exit_on_error():
        """
        Validate configuration and exit if errors found.
        
        Use this in Django's ready() method to fail fast on startup.
        """
        is_valid, errors = ConfigurationValidator.validate_all()
        
        if not is_valid:
            error_msg = "\n".join([
                "",
                "=" * 80,
                "❌ CONFIGURATION ERROR - APPLICATION CANNOT START",
                "=" * 80,
                "",
                "The following configuration errors were found:",
                "",
            ])
            
            for i, error in enumerate(errors, 1):
                error_msg += f"  {i}. {error}\n"
            
            error_msg += "\n"
            error_msg += "Please fix these errors in your .env file and restart the server.\n"
            error_msg += "See ENV_VARIABLES.md for configuration documentation.\n"
            error_msg += "=" * 80
            
            # Print to stderr so it's visible
            print(error_msg, file=sys.stderr)
            
            # Raise exception to prevent Django from starting
            raise ImproperlyConfigured(
                f"Application configuration is invalid. Found {len(errors)} error(s). "
                "See error details above."
            )
        else:
            logger.info("✓ Configuration validation passed - all required settings are present")
    
    @staticmethod
    def print_configuration_summary():
        """Print a summary of the current configuration (for debugging)."""
        summary = [
            "",
            "=" * 80,
            "CONFIGURATION SUMMARY",
            "=" * 80,
            "",
            f"DEBUG MODE: {settings.DEBUG}",
            f"DATABASE: {settings.DATABASES.get('default', {}).get('ENGINE', 'Unknown')}",
            f"SUPABASE URL: {getattr(settings, 'SUPABASE_CONFIG', {}).get('url', 'Not set')}",
            f"ENCRYPTION KEY: {'✓ Set' if getattr(settings, 'FIELD_ENCRYPTION_KEY', '') else '✗ Not set'}",
            "",
            "LLM PROVIDERS:",
            f"  Primary: {getattr(settings, 'LLM_CONFIG', {}).get('primary_provider', 'Not set')}",
            f"  Groq: {'✓ Configured' if getattr(settings, 'LLM_CONFIG', {}).get('groq_api_key') else '✗ Not configured'}",
            f"  OpenAI: {'✓ Configured' if getattr(settings, 'LLM_CONFIG', {}).get('openai_api_key') else '✗ Not configured'}",
            f"  Mistral: {'✓ Configured' if getattr(settings, 'LLM_CONFIG', {}).get('mistral_api_key') else '✗ Not configured'}",
            "",
            "OAUTH:",
            f"  Google Calendar: {'✓ Configured' if getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '') else '✗ Not configured'}",
            "",
            "=" * 80,
            "",
        ]
        
        logger.info("\n".join(summary))

