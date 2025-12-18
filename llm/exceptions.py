"""
LLM-specific exceptions for better error handling.
"""


class LLMException(Exception):
    """Base exception for LLM errors."""
    pass


class LLMRateLimitError(LLMException):
    """LLM provider rate limit exceeded - should retry with backoff."""
    def __init__(self, message: str, retry_after: int = None):
        super().__init__(message)
        self.retry_after = retry_after  # Seconds to wait before retry


class LLMInvalidAPIKeyError(LLMException):
    """Invalid API key - should not retry."""
    pass


class LLMModelNotFoundError(LLMException):
    """Model not found - should fallback to different model."""
    def __init__(self, message: str, model: str = None):
        super().__init__(message)
        self.model = model


class LLMNetworkError(LLMException):
    """Network error - should retry with exponential backoff."""
    pass


class LLMTimeoutError(LLMException):
    """Request timeout - should retry with longer timeout."""
    pass


class LLMContentFilterError(LLMException):
    """Content filtered by provider - should not retry."""
    pass


class LLMContextLengthError(LLMException):
    """Context length exceeded - should reduce context and retry."""
    def __init__(self, message: str, max_tokens: int = None):
        super().__init__(message)
        self.max_tokens = max_tokens
