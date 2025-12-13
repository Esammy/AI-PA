# ai_assistant/core/supabase.py
from supabase import create_client, Client
from django.conf import settings
import logging

logger = logging.getLogger(__name__)

_supabase_client = None
_supabase_admin_client = None
_client_url = None
_client_key = None


def get_supabase_client() -> Client:
    """
    Returns a singleton Supabase client for authentication only.
    Uses anon_key for regular auth operations (signup, signin, etc.).
    Business data stays in PostgreSQL via Django ORM.
    """
    global _supabase_client, _client_url, _client_key
    
    cfg = settings.SUPABASE_CONFIG
    url = cfg.get('url')
    anon_key = cfg.get('anon_key')
    
    # Recreate client if URL or key changed (e.g., after .env update)
    if _supabase_client is None or _client_url != url or _client_key != anon_key:
        if not url:
            error_msg = (
                "SUPABASE_URL environment variable is not set. "
                "Please set it in your .env file: SUPABASE_URL=https://your-project-id.supabase.co\n"
                "Get your Supabase URL from: https://app.supabase.com/project/_/settings/api"
            )
            logger.error(error_msg)
            raise ValueError(error_msg)
        
        if not anon_key:
            error_msg = (
                "SUPABASE_ANON_KEY (or SUPABASE_KEY) environment variable is not set. "
                "Please set it in your .env file.\n"
                "Get your Supabase keys from: https://app.supabase.com/project/_/settings/api"
            )
            logger.error(error_msg)
            raise ValueError(error_msg)
        
        # Validate URL format
        if not url.startswith('http://') and not url.startswith('https://'):
            error_msg = (
                f"Invalid SUPABASE_URL format: '{url}'. "
                "URL must start with http:// or https://\n"
                "Example: https://your-project-id.supabase.co"
            )
            logger.error(error_msg)
            raise ValueError(error_msg)
        
        try:
            # Create client - Supabase library handles HTTP client internally
            _supabase_client = create_client(url, anon_key)
            _client_url = url
            _client_key = anon_key
            logger.info(f"Successfully connected to Supabase at {url}")
        except Exception as e:
            error_msg = (
                f"Failed to connect to Supabase at {url}.\n"
                f"Error: {str(e)}\n\n"
                "Possible causes:\n"
                "1. SUPABASE_URL is incorrect or not set in .env file\n"
                "2. Network connectivity issue\n"
                "3. Supabase project is paused or deleted\n\n"
                "Check your .env file and verify:\n"
                "- SUPABASE_URL=https://your-project-id.supabase.co\n"
                "- SUPABASE_KEY=your-anon-key\n"
                "Get your keys from: https://app.supabase.com/project/_/settings/api"
            )
            logger.error(error_msg)
            raise ValueError(error_msg) from e
    
    return _supabase_client


def clear_supabase_clients():
    """
    Clear cached Supabase clients.
    Useful when .env file is updated or to force reconnection.
    """
    global _supabase_client, _supabase_admin_client, _client_url, _client_key
    _supabase_client = None
    _supabase_admin_client = None
    _client_url = None
    _client_key = None
    logger.info("Cleared cached Supabase clients")


def get_supabase_admin_client() -> Client:
    """
    Returns a Supabase admin client for admin operations only.
    Uses service_role_key for operations like updating user metadata, deleting users, etc.
    Use sparingly and only for admin operations.
    """
    global _supabase_admin_client
    
    cfg = settings.SUPABASE_CONFIG
    url = cfg.get('url')
    service_role_key = cfg.get('service_role_key')
    
    # Recreate client if URL or key changed
    if _supabase_admin_client is None:
        if not url:
            raise ValueError(
                "SUPABASE_URL environment variable is not set. "
                "Please set it in your .env file: SUPABASE_URL=https://your-project.supabase.co"
            )
        
        if not service_role_key:
            raise ValueError(
                "SUPABASE_SERVICE_ROLE_KEY environment variable is not set. "
                "Please set it in your .env file. Get it from: https://app.supabase.com/project/_/settings/api"
            )
        
        try:
            # Create admin client
            _supabase_admin_client = create_client(url, service_role_key)
        except Exception as e:
            logger.error(f"Failed to create Supabase admin client: {e}")
            raise ValueError(
                f"Failed to connect to Supabase admin. Please check your SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY. "
                f"Error: {str(e)}"
            ) from e
    
    return _supabase_admin_client