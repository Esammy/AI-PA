# ai_assistant/core/supabase.py
from functools import lru_cache
from supabase import create_client, Client
from django.conf import settings


@lru_cache
def get_supabase_client() -> Client:
    cfg = settings.SUPABASE_CONFIG
    return create_client(cfg['url'], cfg['service_role_key'])