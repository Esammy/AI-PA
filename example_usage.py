from llm.factory import LLMProviderFactory

# Simple usage
provider = LLMProviderFactory.get_provider_with_fallback()
response = provider.generate("Hello, how are you?")
print(response.content)

# With tracking (in a view)
# response = LLMProviderFactory.generate_with_tracking(
#     prompt="Explain AI",
#     tenant=request.tenant,
# )
# Usage automatically logged to database!