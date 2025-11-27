# ai_assistant/core/supabase.py
from functools import lru_cache
from supabase import create_client, Client
from django.conf import settings
import logging

logger = logging.getLogger(__name__)


@lru_cache
def get_supabase_client() -> Client:
    cfg = settings.SUPABASE_CONFIG
    url = cfg.get('url')
    service_role_key = cfg.get('service_role_key')
    
    if not url:
        raise ValueError(
            "SUPABASE_URL environment variable is not set. "
            "Please set it in your .env file: SUPABASE_URL=https://your-project.supabase.co"
        )
    
    if not service_role_key:
        raise ValueError(
            "SUPABASE_SERVICE_ROLE_KEY environment variable is not set. "
            "Please set it in your .env file."
        )
    
    try:
        return create_client(url, service_role_key)
    except Exception as e:
        logger.error(f"Failed to create Supabase client: {e}")
        raise ValueError(
            f"Failed to connect to Supabase. Please check your SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY. "
            f"Error: {str(e)}"
        ) from e