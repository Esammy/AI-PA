# LLM Module Testing Guide

## Prerequisites

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Set environment variables in `.env`:**
   ```bash
   # At minimum, set your primary provider API key
   LLM_PRIMARY_PROVIDER=groq
   GROQ_API_KEY=your_groq_api_key_here
   
   # Optional: Set fallback providers
   OPENAI_API_KEY=your_openai_key  # Optional
   MISTRAL_API_KEY=your_mistral_key  # Optional
   ```

3. **Ensure you have:**
   - A valid Supabase JWT token (sign in first)
   - Django server running: `python manage.py runserver`

## Test Endpoints

### 1. Check Provider Status

**GET** `/api/v1/llm/providers/`

**Headers:**
```
Authorization: Bearer <your_access_token>
```

**Response:**
```json
{
  "primary_provider": "groq",
  "fallback_order": ["groq", "openai", "mistral"],
  "providers": [
    {
      "name": "groq",
      "provider": "groq",
      "model": "llama-3.1-8b-instant",
      "available": true
    }
  ],
  "total_available": 1
}
```

---

### 2. Test LLM Generation

**POST** `/api/v1/llm/test/`

**Headers:**
```
Authorization: Bearer <your_access_token>
Content-Type: application/json
```

**Body (Basic):**
```json
{
  "prompt": "What is the capital of France?"
}
```

**Body (Advanced):**
```json
{
  "prompt": "Explain quantum computing in simple terms",
  "system_prompt": "You are a helpful science teacher.",
  "provider": "groq",
  "temperature": 0.7
}
```

**Response (Success):**
```json
{
  "success": true,
  "response": "The capital of France is Paris...",
  "provider": "groq",
  "model": "llama-3.1-8b-instant",
  "tokens": {
    "prompt": 8,
    "completion": 15,
    "total": 23
  },
  "cost": "$0.000001",
  "finish_reason": "stop"
}
```

**Response (Error):**
```json
{
  "success": false,
  "error": "No LLM providers available",
  "message": "Failed to generate LLM response. Check your API keys and provider configuration."
}
```

---

## Postman Testing

### Step 1: Sign In First

1. **POST** `/api/v1/auth/signin/`
2. Copy the `access_token` from response
3. Save it as an environment variable: `{{access_token}}`

### Step 2: Test Provider Status

1. **GET** `http://localhost:8000/api/v1/llm/providers/`
2. **Headers:**
   - `Authorization: Bearer {{access_token}}`
3. Check which providers are available

### Step 3: Test LLM Generation

1. **POST** `http://localhost:8000/api/v1/llm/test/`
2. **Headers:**
   - `Authorization: Bearer {{access_token}}`
   - `Content-Type: application/json`
3. **Body (raw JSON):**
   ```json
   {
     "prompt": "Hello, how are you?",
     "system_prompt": "You are a friendly assistant."
   }
   ```

### Step 4: Verify Usage Tracking

After making a request, check the database:

```python
from tenancy.models import LLMUsage

# In Django shell: python manage.py shell
usage = LLMUsage.objects.all().order_by('-occurred_at').first()
print(f"Provider: {usage.provider}")
print(f"Tokens: {usage.total_tokens}")
print(f"Cost: ${usage.cost}")
```

---

## cURL Examples

### Check Providers
```bash
curl -X GET http://localhost:8000/api/v1/llm/providers/ \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN"
```

### Test Generation
```bash
curl -X POST http://localhost:8000/api/v1/llm/test/ \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "What is 2+2?",
    "system_prompt": "You are a math tutor."
  }'
```

---

## Expected Behavior

### ✅ Success Case
- Response contains generated text
- Token counts are accurate
- Cost is calculated
- Usage is logged to `LLMUsage` table
- Provider name and model are returned

### ❌ Error Cases

1. **No API Key:**
   ```json
   {
     "success": false,
     "error": "No LLM providers available"
   }
   ```
   **Fix:** Add API key to `.env` file

2. **Invalid API Key:**
   ```json
   {
     "success": false,
     "error": "Groq API error: Invalid API key"
   }
   ```
   **Fix:** Check your API key in `.env`

3. **No Tenant:**
   ```json
   {
     "error": "Tenant not available. Ensure you are authenticated."
   }
   ```
   **Fix:** Sign in first to get a valid token

4. **Provider Unavailable:**
   - System automatically tries fallback providers
   - If all fail, returns error with details

---

## Testing Different Providers

### Test Groq
```json
{
  "prompt": "Hello",
  "provider": "groq"
}
```

### Test OpenAI
```json
{
  "prompt": "Hello",
  "provider": "openai"
}
```

### Test Mistral
```json
{
  "prompt": "Hello",
  "provider": "mistral"
}
```

---

## Troubleshooting

### Issue: "No LLM providers available"
- Check `.env` file has `GROQ_API_KEY` (or other provider keys)
- Restart Django server after adding keys
- Check provider status endpoint to see what's configured

### Issue: "Failed to initialize provider"
- Check API key is correct
- Verify provider name in config (groq, openai, mistral - lowercase)
- Check Django logs for detailed error

### Issue: "Tenant not available"
- Ensure you're authenticated (have valid JWT token)
- Check `TenantMiddleware` is in `MIDDLEWARE` settings
- Verify tenant exists in database for your user

### Issue: Usage not tracked
- Check database connection
- Verify `LLMUsage` model exists (run migrations)
- Check Django logs for tracking errors

---

## Next Steps

Once testing is successful:
1. ✅ LLM module is working
2. ✅ Usage tracking is functional
3. ✅ Provider fallback works
4. Ready to integrate with agents!

The LLM module is now ready to be used by:
- Orchestrator Agent
- Voice Agent
- Context Agent
- Any other agent needing LLM capabilities

