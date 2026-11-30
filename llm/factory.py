"""
LLM Provider Factory with automatic fallback, retry logic, and usage tracking.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from django.apps import apps
from django.conf import settings
from django.db import transaction

from .base import BaseLLMProvider, LLMResponse, LLMStreamChunk
from .providers import GroqProvider, MistralProvider, OpenAIProvider
from .exceptions import (
    LLMRateLimitError,
    LLMInvalidAPIKeyError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMTimeoutError,
    LLMContextLengthError,
)

logger = logging.getLogger(__name__)


class LLMProviderFactory:
    """
    Factory for creating and managing LLM providers with automatic fallback.

    Handles:
    - Provider selection based on configuration
    - Automatic fallback if primary provider fails
    - Usage tracking and cost calculation
    - Tenant-scoped usage logging
    """

    _providers: dict[str, BaseLLMProvider] = {}
    _fallback_order: list[str] = []

    @classmethod
    def initialize(cls):
        """Initialize providers from settings."""
        llm_config = getattr(settings, 'LLM_CONFIG', {})

        # Get primary provider
        primary = llm_config.get('primary_provider', 'groq').lower()
        fallback_providers = llm_config.get('fallback_providers', ['openai', 'mistral'])

        cls._fallback_order = [primary] + [p for p in fallback_providers if p != primary]

        # Initialize all configured providers
        for provider_name in cls._fallback_order:
            try:
                provider = cls._create_provider(provider_name, llm_config)
                if provider and provider.is_available():
                    cls._providers[provider_name] = provider
                    logger.info(f"Initialized LLM provider: {provider_name}")
            except Exception as e:
                logger.warning(f"Failed to initialize {provider_name}: {e}")

    @classmethod
    def _create_provider(cls, provider_name: str, config: dict) -> Optional[BaseLLMProvider]:
        """Create a provider instance."""
        provider_name = provider_name.lower()

        if provider_name == 'groq':
            api_key = config.get('groq_api_key') or settings.SUPABASE_CONFIG.get('groq_api_key')
            # Strip whitespace and check if key is valid
            if api_key:
                api_key = str(api_key).strip()
            if api_key:
                model = config.get('groq_model', 'llama-3.1-8b-instant')
                return GroqProvider(api_key, model, **config.get('groq_config', {}))

        elif provider_name == 'openai':
            api_key = config.get('openai_api_key') or settings.SUPABASE_CONFIG.get('openai_api_key')
            model = config.get('openai_model', 'gpt-4o-mini')
            if api_key:
                return OpenAIProvider(api_key, model, **config.get('openai_config', {}))

        elif provider_name == 'mistral':
            api_key = config.get('mistral_api_key') or settings.SUPABASE_CONFIG.get('mistral_api_key')
            model = config.get('mistral_model', 'mistral-small-latest')
            if api_key:
                return MistralProvider(api_key, model, **config.get('mistral_config', {}))

        return None

    @classmethod
    def get_provider(cls, provider_name: Optional[str] = None) -> Optional[BaseLLMProvider]:
        """
        Get a provider instance.

        Args:
            provider_name: Name of provider (groq, openai, mistral)
                          If None, returns primary provider

        Returns:
            Provider instance or None if not available
        """
        if not cls._providers:
            cls.initialize()

        if provider_name:
            return cls._providers.get(provider_name.lower())

        # Return primary provider
        if cls._fallback_order:
            return cls._providers.get(cls._fallback_order[0])

        return None

    @classmethod
    def get_provider_with_fallback(cls, provider_name: Optional[str] = None) -> Optional[BaseLLMProvider]:
        """
        Get a provider with automatic fallback.

        Tries the specified provider (or primary), then falls back to others
        if the primary fails.

        Args:
            provider_name: Preferred provider name

        Returns:
            First available provider in fallback chain
        """
        if not cls._providers:
            cls.initialize()

        providers_to_try = []
        if provider_name:
            providers_to_try.append(provider_name.lower())
            providers_to_try.extend([p for p in cls._fallback_order if p != provider_name.lower()])
        else:
            providers_to_try = cls._fallback_order

        for name in providers_to_try:
            provider = cls._providers.get(name)
            if provider and provider.is_available():
                return provider

        return None

    @classmethod
    def generate_with_tracking(
        cls,
        prompt: str,
        tenant,  # Tenant instance - type hint removed to avoid import
        system_prompt: Optional[str] = None,
        provider_name: Optional[str] = None,
        **kwargs,
    ) -> LLMResponse:
        """
        Generate response with automatic fallback and usage tracking.
        
        Tries all available providers in fallback order until one succeeds.

        Args:
            prompt: User prompt
            tenant: Tenant instance for usage tracking
            system_prompt: Optional system prompt
            provider_name: Preferred provider (optional)
            **kwargs: Additional LLM parameters

        Returns:
            LLMResponse with generated content

        Raises:
            RuntimeError: If all providers fail
        """
        if not cls._providers:
            cls.initialize()
        
        # Build list of providers to try
        providers_to_try = []
        if provider_name:
            # Start with preferred provider, then fallback order
            providers_to_try.append(provider_name.lower())
            providers_to_try.extend([p for p in cls._fallback_order if p != provider_name.lower()])
        else:
            # Use default fallback order
            providers_to_try = cls._fallback_order.copy()
        
        last_error = None
        attempted_providers = []
        
        context_error = None
        for name in providers_to_try:
            provider = cls._providers.get(name)
            if not provider or not provider.is_available():
                logger.debug(f"Skipping unavailable provider: {name}")
                continue
            
            attempted_providers.append(name)
            
            try:
                logger.info(f"Attempting LLM generation with provider: {name}")
                
                # Try with retry logic for transient errors
                response = cls._generate_with_retry(provider, prompt, system_prompt, **kwargs)
                
                # Track usage
                cls._track_usage(tenant, provider, response)
                
                logger.info(f"✓ Successfully generated response using {name}")
                return response
                
            except LLMInvalidAPIKeyError as e:
                # Don't retry invalid API key - fail fast
                last_error = e
                logger.error(f"Provider {name} has invalid API key: {e}")
                continue
                
            except LLMModelNotFoundError as e:
                # Model not found - try next provider
                last_error = e
                logger.warning(f"Provider {name} model not found: {e}")
                continue
                
            except (LLMRateLimitError, LLMNetworkError, LLMTimeoutError) as e:
                # Transient errors - already retried, try next provider
                last_error = e
                logger.warning(f"Provider {name} failed after retries: {e}")
                continue

            except LLMContextLengthError as e:
                # Another provider may have a larger context window; if none
                # does, re-raise this (below) so callers can tell the user the
                # input is too long instead of getting a generic RuntimeError.
                last_error = e
                context_error = e
                logger.warning(f"Provider {name}: input exceeds context length: {e}")
                continue
                
            except Exception as e:
                last_error = e
                logger.warning(
                    f"Provider {name} failed: {e}. "
                    f"Trying next provider if available..."
                )
                continue
        
        # All providers failed
        if context_error is not None:
            raise context_error
        error_msg = (
            f"All LLM providers failed. "
            f"Attempted: {', '.join(attempted_providers)}. "
            f"Last error: {last_error}"
        )
        logger.error(error_msg)
        raise RuntimeError(error_msg)

    @classmethod
    def stream_with_tracking(
        cls,
        prompt: str,
        tenant,  # Tenant instance - type hint removed to avoid import
        system_prompt: Optional[str] = None,
        provider_name: Optional[str] = None,
        **kwargs,
    ):
        """
        Stream response with usage tracking.

        Note: Usage is tracked after streaming completes.

        Args:
            prompt: User prompt
            tenant: Tenant instance for usage tracking
            system_prompt: Optional system prompt
            provider_name: Preferred provider (optional)
            **kwargs: Additional LLM parameters

        Yields:
            LLMStreamChunk objects
        """
        provider = cls.get_provider_with_fallback(provider_name)
        if not provider:
            raise RuntimeError("No LLM providers available")

        try:
            content_parts = []
            for chunk in provider.stream(prompt, system_prompt=system_prompt, **kwargs):
                content_parts.append(chunk.content)
                yield chunk

            # Track usage (approximate - streaming doesn't always provide exact counts)
            # We'll create a mock response for tracking
            if content_parts:
                full_content = ''.join(content_parts)
                # Estimate tokens (rough: 1 token ≈ 4 characters)
                estimated_prompt_tokens = len(prompt) // 4
                estimated_completion_tokens = len(full_content) // 4

                mock_response = LLMResponse(
                    content=full_content,
                    model=provider.get_model(),
                    provider=provider.get_provider_name(),
                    prompt_tokens=estimated_prompt_tokens,
                    completion_tokens=estimated_completion_tokens,
                )
                cls._track_usage(tenant, provider, mock_response)

        except Exception as e:
            logger.error(f"Streaming failed: {e}")
            raise RuntimeError(f"LLM streaming failed: {e}") from e

    @classmethod
    def _generate_with_retry(
        cls,
        provider: BaseLLMProvider,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_retries: int = 3,
        **kwargs,
    ) -> LLMResponse:
        """
        Generate with exponential backoff retry for transient errors.
        
        Args:
            provider: LLM provider instance
            prompt: User prompt
            system_prompt: Optional system prompt
            max_retries: Maximum retry attempts
            **kwargs: Additional LLM parameters
        
        Returns:
            LLMResponse
        
        Raises:
            LLMException: If all retries fail
        """
        last_error = None
        
        for attempt in range(max_retries):
            try:
                return provider.generate(prompt, system_prompt=system_prompt, **kwargs)
                
            except LLMRateLimitError as e:
                # Rate limit - wait and retry
                wait_time = e.retry_after if hasattr(e, 'retry_after') and e.retry_after else (2 ** attempt)
                last_error = e
                if attempt == max_retries - 1:
                    raise
                # Cap the wait: this runs inside a synchronous request, and a
                # large provider retry_after would block the worker for minutes
                # before falling back to the next provider.
                wait_time = min(wait_time, 10)
                logger.warning(f"Rate limit hit, waiting {wait_time}s before retry {attempt + 1}/{max_retries}")
                time.sleep(wait_time)
                
            except (LLMNetworkError, LLMTimeoutError) as e:
                # Network/timeout - exponential backoff
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt  # 1s, 2s, 4s
                    logger.warning(f"Transient error, retrying in {wait_time}s (attempt {attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                    last_error = e
                else:
                    raise
                    
            except (LLMInvalidAPIKeyError, LLMModelNotFoundError, LLMContextLengthError) as e:
                # Don't retry these - fail fast
                raise
                
            except Exception as e:
                # Unknown error - don't retry
                raise
        
        # All retries exhausted
        raise last_error if last_error else RuntimeError("All retries failed")
    
    @classmethod
    def _track_usage(cls, tenant, provider: BaseLLMProvider, response: LLMResponse):
        """Track LLM usage in database."""
        try:
            # Lazy load model to avoid circular import
            LLMUsage = apps.get_model('tenancy', 'LLMUsage')
            
            cost = provider.calculate_cost(response.prompt_tokens, response.completion_tokens, response.model)

            with transaction.atomic():
                LLMUsage.objects.create(
                    tenant=tenant,
                    provider=response.provider,
                    model=response.model,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    total_tokens=response.total_tokens,
                    cost=cost,
                    currency='USD',
                    metadata=response.metadata,
                )
        except Exception as e:
            logger.error(f"Failed to track LLM usage: {e}")


def get_llm_provider(provider_name: Optional[str] = None) -> Optional[BaseLLMProvider]:
    """
    Convenience function to get an LLM provider.

    Args:
        provider_name: Optional provider name (groq, openai, mistral)

    Returns:
        Provider instance or None
    """
    return LLMProviderFactory.get_provider(provider_name)

