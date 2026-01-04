# LLM Provider Abstraction Module

This module provides a unified interface for multiple LLM providers (Groq, OpenAI, Mistral) with automatic fallback, usage tracking, and streaming support.

## Features

- ✅ **Unified Interface**: Same API for all providers
- ✅ **Automatic Fallback**: Falls back to alternative providers if primary fails
- ✅ **Usage Tracking**: Automatically tracks token usage and costs per tenant
- ✅ **Streaming Support**: Both sync and async streaming
- ✅ **Cost Calculation**: Built-in cost calculation per provider
- ✅ **Configuration-Based**: Easy provider switching via environment variables

## Quick Start

### 1. Environment Variables

Add to your `.env` file:

```bash
# Primary provider (groq, openai, or mistral)
LLM_PRIMARY_PROVIDER=groq

# Fallback providers (comma-separated)
LLM_FALLBACK_PROVIDERS=openai,mistral

# Groq Configuration
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=llama-3.1-8b-instant
GROQ_TEMPERATURE=0.7

# OpenAI Configuration
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-4o-mini
OPENAI_TEMPERATURE=0.7

# Mistral Configuration
MISTRAL_API_KEY=your_mistral_api_key
MISTRAL_MODEL=mistral-small-latest
MISTRAL_TEMPERATURE=0.7
```

### 2. Basic Usage

```python
from llm.factory import LLMProviderFactory
from tenancy.models import Tenant

# Get provider (with automatic fallback)
provider = LLMProviderFactory.get_provider_with_fallback()

# Generate response
response = provider.generate(
    prompt="What is the capital of France?",
    system_prompt="You are a helpful assistant.",
    temperature=0.7,
)

print(response.content)
print(f"Tokens: {response.total_tokens}")
print(f"Cost: ${provider.calculate_cost(response.prompt_tokens, response.completion_tokens)}")
```

### 3. With Usage Tracking

```python
from llm.factory import LLMProviderFactory
from tenancy.models import Tenant

tenant = request.tenant  # From authenticated request

# Generate with automatic tracking
response = LLMProviderFactory.generate_with_tracking(
    prompt="Explain quantum computing",
    tenant=tenant,
    system_prompt="You are a science teacher.",
)

# Usage is automatically logged to LLMUsage model
```

### 4. Streaming

```python
from llm.factory import LLMProviderFactory

provider = LLMProviderFactory.get_provider_with_fallback()

# Stream response
for chunk in provider.stream("Tell me a story"):
    print(chunk.content, end='', flush=True)
```

### 5. In Django Views

```python
from rest_framework.views import APIView
from rest_framework.response import Response
from llm.factory import LLMProviderFactory

class ChatView(APIView):
    def post(self, request):
        prompt = request.data.get('prompt')
        tenant = request.tenant
        
        response = LLMProviderFactory.generate_with_tracking(
            prompt=prompt,
            tenant=tenant,
            system_prompt="You are a helpful assistant.",
        )
        
        return Response({
            'response': response.content,
            'tokens': response.total_tokens,
            'provider': response.provider,
        })
```

## Provider-Specific Models

### Groq
- `llama-3.1-8b-instant` (default, fast & cheap)
- `llama-3.1-70b-versatile` (more capable)
- `llama-3.3-70b-versatile`
- `mixtral-8x7b-32768`
- `gemma-7b-it`

### OpenAI
- `gpt-4o-mini` (default, cost-effective)
- `gpt-4o` (most capable)
- `gpt-4-turbo`
- `gpt-4`
- `gpt-3.5-turbo`

### Mistral
- `mistral-small-latest` (default)
- `mistral-medium-latest`
- `mistral-large-latest`
- `pixtral-12b-2409`

## API Reference

### BaseLLMProvider

All providers implement this interface:

```python
class BaseLLMProvider:
    def generate(prompt, system_prompt=None, temperature=0.7, max_tokens=None) -> LLMResponse
    def stream(prompt, system_prompt=None, temperature=0.7, max_tokens=None) -> Iterator[LLMStreamChunk]
    async def agenerate(prompt, system_prompt=None, temperature=0.7, max_tokens=None) -> LLMResponse
    async def astream(prompt, system_prompt=None, temperature=0.7, max_tokens=None) -> AsyncIterator[LLMStreamChunk]
    def calculate_cost(prompt_tokens, completion_tokens, model=None) -> float
    def is_available() -> bool
```

### LLMProviderFactory

```python
# Get primary provider
provider = LLMProviderFactory.get_provider()

# Get specific provider
provider = LLMProviderFactory.get_provider('groq')

# Get provider with fallback
provider = LLMProviderFactory.get_provider_with_fallback()

# Generate with tracking
response = LLMProviderFactory.generate_with_tracking(
    prompt="...",
    tenant=tenant,
    system_prompt="...",
)
```

## Usage Tracking

All LLM usage is automatically tracked in the `LLMUsage` model:

- Token counts (prompt, completion, total)
- Cost calculation (USD)
- Provider and model used
- Tenant-scoped
- Timestamped

Query usage:
```python
from tenancy.models import LLMUsage

# Get usage for tenant
usage = LLMUsage.objects.for_tenant(tenant).all()

# Get total cost
total_cost = sum(u.cost for u in usage)
```

## Error Handling

The factory automatically handles:
- Provider unavailability → Falls back to next provider
- API errors → Tries fallback providers
- Configuration errors → Logs and continues

## Cost Calculation

Each provider includes built-in pricing tables. Costs are calculated automatically based on:
- Prompt tokens
- Completion tokens
- Model used

Pricing is per 1M tokens and updated based on provider pricing pages.

## Testing

```python
# Test provider availability
provider = LLMProviderFactory.get_provider('groq')
if provider and provider.is_available():
    response = provider.generate("Hello")
    print(response.content)
```

## Next Steps

This module will be used by:
- Orchestrator Agent (for decision making)
- Voice Agent (for conversation)
- Context Agent (for RAG queries)
- All other agents requiring LLM capabilities

