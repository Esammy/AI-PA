"""
LLM Provider Implementations using LangChain.
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator, Iterator, Optional

import time
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI
from langchain_mistralai import ChatMistralAI

from .base import BaseLLMProvider, LLMResponse, LLMStreamChunk
from .exceptions import (
    LLMRateLimitError,
    LLMInvalidAPIKeyError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMTimeoutError,
    LLMContextLengthError,
)


class GroqProvider(BaseLLMProvider):
    """
    Groq LLM provider implementation.

    Groq provides fast inference with various models.
    Pricing: https://console.groq.com/docs/pricing
    """

    # Groq pricing per 1M tokens (as of 2024)
    PRICING = {
        'llama-3.1-8b-instant': {'prompt': 0.05, 'completion': 0.05},
        'llama-3.1-70b-versatile': {'prompt': 0.59, 'completion': 0.79},
        'llama-3.3-70b-versatile': {'prompt': 0.59, 'completion': 0.79},
        'mixtral-8x7b-32768': {'prompt': 0.24, 'completion': 0.24},
        'gemma-7b-it': {'prompt': 0.07, 'completion': 0.07},
    }

    def __init__(self, api_key: str, model: str = 'llama-3.1-8b-instant', **kwargs):
        super().__init__(api_key, model, **kwargs)
        self.client: Optional[BaseChatModel] = None
        self._initialize_client()

    def _initialize_client(self):
        """Initialize the LangChain Groq client."""
        try:
            # For Qwen models, disable thinking mode to prevent thought process output
            extra_params = {}
            if 'qwen' in self.model.lower():
                # Disable thinking mode for Qwen models via extra_body
                # LangChain ChatGroq supports model_kwargs for extra parameters
                extra_params['model_kwargs'] = {'enable_thinking': False}
            
            self.client = ChatGroq(
                groq_api_key=self.api_key,
                model_name=self.model,
                temperature=self.config.get('temperature', 0.7),
                **{k: v for k, v in self.config.items() if k != 'temperature'},
                **extra_params,
            )
        except Exception as e:
            raise ValueError(f"Failed to initialize Groq client: {e}")

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> LLMResponse:
        """Generate a non-streaming response."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            response = self._bound_client(temperature, max_tokens).invoke(messages)
            usage = response.response_metadata.get('usage', {}) if hasattr(response, 'response_metadata') else {}

            return LLMResponse(
                content=response.content,
                model=self.model,
                provider='groq',
                prompt_tokens=usage.get('prompt_tokens', 0),
                completion_tokens=usage.get('completion_tokens', 0),
                total_tokens=usage.get('total_tokens', 0),
                finish_reason=usage.get('finish_reason'),
                metadata={'response_metadata': getattr(response, 'response_metadata', {})},
            )
        except Exception as e:
            # Parse error and raise specific exception
            error_msg = str(e).lower()
            
            if 'rate limit' in error_msg or '429' in error_msg:
                raise LLMRateLimitError(f"Groq rate limit exceeded: {e}") from e
            elif 'invalid api key' in error_msg or 'unauthorized' in error_msg or '401' in error_msg:
                raise LLMInvalidAPIKeyError(f"Invalid Groq API key: {e}") from e
            elif 'model not found' in error_msg or '404' in error_msg:
                raise LLMModelNotFoundError(f"Groq model not found: {e}", model=self.model) from e
            elif 'timeout' in error_msg or 'timed out' in error_msg:
                raise LLMTimeoutError(f"Groq request timeout: {e}") from e
            elif 'connection' in error_msg or 'network' in error_msg:
                raise LLMNetworkError(f"Groq network error: {e}") from e
            elif 'context length' in error_msg or 'too long' in error_msg:
                raise LLMContextLengthError(f"Groq context length exceeded: {e}") from e
            else:
                raise RuntimeError(f"Groq API error: {e}") from e

    def stream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> Iterator[LLMStreamChunk]:
        """Generate a streaming response."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            for chunk in self._bound_client(temperature, max_tokens).stream(messages):
                if isinstance(chunk, ChatGenerationChunk):
                    yield LLMStreamChunk(
                        content=chunk.text,
                        model=self.model,
                        provider='groq',
                        is_complete=False,
                        metadata={'chunk': chunk.dict() if hasattr(chunk, 'dict') else {}},
                    )
        except Exception as e:
            raise RuntimeError(f"Groq streaming error: {e}") from e

    async def agenerate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> LLMResponse:
        """Async generate."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            response = await self._bound_client(temperature, max_tokens).ainvoke(messages)
            usage = response.response_metadata.get('usage', {}) if hasattr(response, 'response_metadata') else {}

            return LLMResponse(
                content=response.content,
                model=self.model,
                provider='groq',
                prompt_tokens=usage.get('prompt_tokens', 0),
                completion_tokens=usage.get('completion_tokens', 0),
                total_tokens=usage.get('total_tokens', 0),
                finish_reason=usage.get('finish_reason'),
                metadata={'response_metadata': getattr(response, 'response_metadata', {})},
            )
        except Exception as e:
            raise RuntimeError(f"Groq async API error: {e}") from e

    async def astream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Async stream."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            async for chunk in self._bound_client(temperature, max_tokens).astream(messages):
                if isinstance(chunk, ChatGenerationChunk):
                    yield LLMStreamChunk(
                        content=chunk.text,
                        model=self.model,
                        provider='groq',
                        is_complete=False,
                        metadata={'chunk': chunk.dict() if hasattr(chunk, 'dict') else {}},
                    )
        except Exception as e:
            raise RuntimeError(f"Groq async streaming error: {e}") from e

    def calculate_cost(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        model: Optional[str] = None,
    ) -> float:
        """Calculate cost in USD."""
        model = model or self.model
        pricing = self.PRICING.get(model, self.PRICING.get('llama-3.1-8b-instant'))

        prompt_cost = (prompt_tokens / 1_000_000) * pricing['prompt']
        completion_cost = (completion_tokens / 1_000_000) * pricing['completion']

        return prompt_cost + completion_cost

    def is_available(self) -> bool:
        """Check if Groq is available."""
        return bool(self.api_key and self.client is not None)


class OpenAIProvider(BaseLLMProvider):
    """
    OpenAI LLM provider implementation.

    Supports GPT-4, GPT-3.5, and other OpenAI models.
    Pricing: https://openai.com/pricing
    """

    # OpenAI pricing per 1M tokens (as of 2024)
    PRICING = {
        'gpt-4o': {'prompt': 2.50, 'completion': 10.00},
        'gpt-4o-mini': {'prompt': 0.15, 'completion': 0.60},
        'gpt-4-turbo': {'prompt': 10.00, 'completion': 30.00},
        'gpt-4': {'prompt': 30.00, 'completion': 60.00},
        'gpt-3.5-turbo': {'prompt': 0.50, 'completion': 1.50},
    }

    def __init__(self, api_key: str, model: str = 'gpt-4o-mini', **kwargs):
        super().__init__(api_key, model, **kwargs)
        self.client: Optional[BaseChatModel] = None
        self._initialize_client()

    def _initialize_client(self):
        """Initialize the LangChain OpenAI client."""
        try:
            self.client = ChatOpenAI(
                openai_api_key=self.api_key,
                model_name=self.model,
                temperature=self.config.get('temperature', 0.7),
                **{k: v for k, v in self.config.items() if k != 'temperature'},
            )
        except Exception as e:
            raise ValueError(f"Failed to initialize OpenAI client: {e}")

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> LLMResponse:
        """Generate a non-streaming response."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            response = self._bound_client(temperature, max_tokens).invoke(messages)
            usage = response.response_metadata.get('token_usage', {}) if hasattr(response, 'response_metadata') else {}

            return LLMResponse(
                content=response.content,
                model=self.model,
                provider='openai',
                prompt_tokens=usage.get('prompt_tokens', 0),
                completion_tokens=usage.get('completion_tokens', 0),
                total_tokens=usage.get('total_tokens', 0),
                finish_reason=usage.get('finish_reason'),
                metadata={'response_metadata': getattr(response, 'response_metadata', {})},
            )
        except Exception as e:
            raise RuntimeError(f"OpenAI API error: {e}") from e

    def stream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> Iterator[LLMStreamChunk]:
        """Generate a streaming response."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            for chunk in self._bound_client(temperature, max_tokens).stream(messages):
                if isinstance(chunk, ChatGenerationChunk):
                    yield LLMStreamChunk(
                        content=chunk.text,
                        model=self.model,
                        provider='openai',
                        is_complete=False,
                        metadata={'chunk': chunk.dict() if hasattr(chunk, 'dict') else {}},
                    )
        except Exception as e:
            raise RuntimeError(f"OpenAI streaming error: {e}") from e

    async def agenerate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> LLMResponse:
        """Async generate."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            response = await self._bound_client(temperature, max_tokens).ainvoke(messages)
            usage = response.response_metadata.get('token_usage', {}) if hasattr(response, 'response_metadata') else {}

            return LLMResponse(
                content=response.content,
                model=self.model,
                provider='openai',
                prompt_tokens=usage.get('prompt_tokens', 0),
                completion_tokens=usage.get('completion_tokens', 0),
                total_tokens=usage.get('total_tokens', 0),
                finish_reason=usage.get('finish_reason'),
                metadata={'response_metadata': getattr(response, 'response_metadata', {})},
            )
        except Exception as e:
            raise RuntimeError(f"OpenAI async API error: {e}") from e

    async def astream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Async stream."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            async for chunk in self._bound_client(temperature, max_tokens).astream(messages):
                if isinstance(chunk, ChatGenerationChunk):
                    yield LLMStreamChunk(
                        content=chunk.text,
                        model=self.model,
                        provider='openai',
                        is_complete=False,
                        metadata={'chunk': chunk.dict() if hasattr(chunk, 'dict') else {}},
                    )
        except Exception as e:
            raise RuntimeError(f"OpenAI async streaming error: {e}") from e

    def calculate_cost(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        model: Optional[str] = None,
    ) -> float:
        """Calculate cost in USD."""
        model = model or self.model
        pricing = self.PRICING.get(model, self.PRICING.get('gpt-3.5-turbo'))

        prompt_cost = (prompt_tokens / 1_000_000) * pricing['prompt']
        completion_cost = (completion_tokens / 1_000_000) * pricing['completion']

        return prompt_cost + completion_cost

    def is_available(self) -> bool:
        """Check if OpenAI is available."""
        return bool(self.api_key and self.client is not None)


class MistralProvider(BaseLLMProvider):
    """
    Mistral AI LLM provider implementation.

    Supports Mistral models (Mistral Large, Medium, Small).
    Pricing: https://mistral.ai/pricing/
    """

    # Mistral pricing per 1M tokens (as of 2024)
    PRICING = {
        'mistral-large-latest': {'prompt': 2.70, 'completion': 8.10},
        'mistral-medium-latest': {'prompt': 2.70, 'completion': 8.10},
        'mistral-small-latest': {'prompt': 0.20, 'completion': 0.60},
        'pixtral-12b-2409': {'prompt': 0.20, 'completion': 0.60},
    }

    def __init__(self, api_key: str, model: str = 'mistral-small-latest', **kwargs):
        super().__init__(api_key, model, **kwargs)
        self.client: Optional[BaseChatModel] = None
        self._initialize_client()

    def _initialize_client(self):
        """Initialize the LangChain Mistral client."""
        try:
            self.client = ChatMistralAI(
                mistral_api_key=self.api_key,
                model=self.model,
                temperature=self.config.get('temperature', 0.7),
                **{k: v for k, v in self.config.items() if k != 'temperature'},
            )
        except Exception as e:
            raise ValueError(f"Failed to initialize Mistral client: {e}")

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> LLMResponse:
        """Generate a non-streaming response."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            response = self._bound_client(temperature, max_tokens).invoke(messages)
            usage = response.response_metadata.get('token_usage', {}) if hasattr(response, 'response_metadata') else {}

            return LLMResponse(
                content=response.content,
                model=self.model,
                provider='mistral',
                prompt_tokens=usage.get('prompt_tokens', 0),
                completion_tokens=usage.get('completion_tokens', 0),
                total_tokens=usage.get('total_tokens', 0),
                finish_reason=usage.get('finish_reason'),
                metadata={'response_metadata': getattr(response, 'response_metadata', {})},
            )
        except Exception as e:
            raise RuntimeError(f"Mistral API error: {e}") from e

    def stream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> Iterator[LLMStreamChunk]:
        """Generate a streaming response."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            for chunk in self._bound_client(temperature, max_tokens).stream(messages):
                if isinstance(chunk, ChatGenerationChunk):
                    yield LLMStreamChunk(
                        content=chunk.text,
                        model=self.model,
                        provider='mistral',
                        is_complete=False,
                        metadata={'chunk': chunk.dict() if hasattr(chunk, 'dict') else {}},
                    )
        except Exception as e:
            raise RuntimeError(f"Mistral streaming error: {e}") from e

    async def agenerate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> LLMResponse:
        """Async generate."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            response = await self._bound_client(temperature, max_tokens).ainvoke(messages)
            usage = response.response_metadata.get('token_usage', {}) if hasattr(response, 'response_metadata') else {}

            return LLMResponse(
                content=response.content,
                model=self.model,
                provider='mistral',
                prompt_tokens=usage.get('prompt_tokens', 0),
                completion_tokens=usage.get('completion_tokens', 0),
                total_tokens=usage.get('total_tokens', 0),
                finish_reason=usage.get('finish_reason'),
                metadata={'response_metadata': getattr(response, 'response_metadata', {})},
            )
        except Exception as e:
            raise RuntimeError(f"Mistral async API error: {e}") from e

    async def astream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **kwargs,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Async stream."""
        if not self.client:
            self._initialize_client()

        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=prompt))

        try:
            async for chunk in self._bound_client(temperature, max_tokens).astream(messages):
                if isinstance(chunk, ChatGenerationChunk):
                    yield LLMStreamChunk(
                        content=chunk.text,
                        model=self.model,
                        provider='mistral',
                        is_complete=False,
                        metadata={'chunk': chunk.dict() if hasattr(chunk, 'dict') else {}},
                    )
        except Exception as e:
            raise RuntimeError(f"Mistral async streaming error: {e}") from e

    def calculate_cost(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        model: Optional[str] = None,
    ) -> float:
        """Calculate cost in USD."""
        model = model or self.model
        pricing = self.PRICING.get(model, self.PRICING.get('mistral-small-latest'))

        prompt_cost = (prompt_tokens / 1_000_000) * pricing['prompt']
        completion_cost = (completion_tokens / 1_000_000) * pricing['completion']

        return prompt_cost + completion_cost

    def is_available(self) -> bool:
        """Check if Mistral is available."""
        return bool(self.api_key and self.client is not None)

