from django.apps import AppConfig


class LlmConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'llm'

    def ready(self):
        """Initialize LLM providers when app is ready."""
        from .factory import LLMProviderFactory
        LLMProviderFactory.initialize()