"""
LLM Service for Meeting Transcript Enhancement.

Provides two main functions:
1. Format transcript: Fix grammar, punctuation, and sentence structure
2. Summarize transcript: Generate concise summary with key points and action items
"""
import logging
from typing import Optional

from llm.factory import LLMProviderFactory
from llm.exceptions import (
    LLMRateLimitError,
    LLMInvalidAPIKeyError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMTimeoutError,
    LLMContextLengthError,
)

logger = logging.getLogger(__name__)


class TranscriptEnhancementService:
    """Service for enhancing meeting transcripts using LLM."""
    
    # System prompts for different enhancement tasks
    FORMAT_SYSTEM_PROMPT = """You are a professional transcript editor. Your task is to fix grammar, punctuation, and sentence structure in meeting transcripts.

            Rules:
            - Fix grammatical errors (missing words like 'is', 'are', 'the', etc.)
            - Correct punctuation (periods, commas, question marks)
            - Improve sentence structure for readability
            - DO NOT change the meaning or intent of what was said
            - DO NOT remove any content or ideas
            - DO NOT add new information that wasn't in the original
            - Maintain the conversational tone
            - Keep all technical terms and proper nouns as they are

            Return ONLY the corrected transcript without any additional commentary."""

    SUMMARY_SYSTEM_PROMPT = """You are a professional meeting summarizer. Your task is to create a concise, well-structured summary of meeting transcripts.

        Your summary should include:
        1. **Overview**: A brief 2-3 sentence summary of what the meeting was about
        2. **Key Points**: Main topics and decisions discussed (bullet points)
        3. **Action Items**: Tasks, follow-ups, or next steps mentioned (bullet points)
        4. **Important Notes**: Any critical information worth highlighting (bullet points)

        Format your response with clear markdown headings and bullet points.
        Be concise but comprehensive. Focus on actionable information."""

    @classmethod
    def format_transcript(
        cls,
        original_text: str,
        tenant=None,
        temperature: float = 0.3,
    ) -> str:
        """
        Format and correct a meeting transcript using LLM.
        
        Args:
            original_text: The original transcript text to format
            tenant: Optional tenant for usage tracking
            temperature: LLM temperature (lower = more consistent)
            
        Returns:
            Formatted transcript text
            
        Raises:
            ValueError: If original_text is empty
            LLMError: If LLM processing fails
        """
        if not original_text or not original_text.strip():
            raise ValueError("Original text cannot be empty")
        
        logger.info(f"Formatting transcript (length: {len(original_text)} chars)")
        
        try:
            # Get LLM provider with fallback
            provider = LLMProviderFactory.get_provider_with_fallback()
            
            if not provider:
                raise RuntimeError("No LLM provider available")
            
            # Generate formatted transcript
            if tenant:
                response = LLMProviderFactory.generate_with_tracking(
                    prompt=original_text,
                    system_prompt=cls.FORMAT_SYSTEM_PROMPT,
                    tenant=tenant,
                    temperature=temperature,
                    max_tokens=None,  # Let it use as many tokens as needed
                )
            else:
                response = provider.generate(
                    prompt=original_text,
                    system_prompt=cls.FORMAT_SYSTEM_PROMPT,
                    temperature=temperature,
                    max_tokens=None,
                )
            
            formatted_text = response.content.strip()
            
            logger.info(
                f"Transcript formatted successfully. "
                f"Original: {len(original_text)} chars, "
                f"Formatted: {len(formatted_text)} chars, "
                f"Tokens used: {response.total_tokens}"
            )
            
            return formatted_text
            
        except LLMContextLengthError as e:
            logger.error(f"Transcript too long for LLM context: {e}")
            raise ValueError("Transcript is too long to process. Please try with a shorter transcript.")
        except (LLMRateLimitError, LLMNetworkError, LLMTimeoutError) as e:
            logger.error(f"LLM service error: {e}")
            raise RuntimeError(f"Failed to format transcript: {str(e)}")
        except Exception as e:
            logger.error(f"Unexpected error formatting transcript: {e}", exc_info=True)
            raise RuntimeError(f"Failed to format transcript: {str(e)}")
    
    @classmethod
    def summarize_transcript(
        cls,
        original_text: str,
        tenant=None,
        temperature: float = 0.5,
    ) -> str:
        """
        Generate a summary of a meeting transcript using LLM.
        
        Args:
            original_text: The original transcript text to summarize
            tenant: Optional tenant for usage tracking
            temperature: LLM temperature (moderate for creative summaries)
            
        Returns:
            Summary text with key points and action items
            
        Raises:
            ValueError: If original_text is empty
            LLMError: If LLM processing fails
        """
        if not original_text or not original_text.strip():
            raise ValueError("Original text cannot be empty")
        
        logger.info(f"Summarizing transcript (length: {len(original_text)} chars)")
        
        try:
            # Get LLM provider with fallback
            provider = LLMProviderFactory.get_provider_with_fallback()
            
            if not provider:
                raise RuntimeError("No LLM provider available")
            
            # Generate summary
            if tenant:
                response = LLMProviderFactory.generate_with_tracking(
                    prompt=original_text,
                    system_prompt=cls.SUMMARY_SYSTEM_PROMPT,
                    tenant=tenant,
                    temperature=temperature,
                    max_tokens=None,
                )
            else:
                response = provider.generate(
                    prompt=original_text,
                    system_prompt=cls.SUMMARY_SYSTEM_PROMPT,
                    temperature=temperature,
                    max_tokens=None,
                )
            
            summary_text = response.content.strip()
            
            logger.info(
                f"Transcript summarized successfully. "
                f"Original: {len(original_text)} chars, "
                f"Summary: {len(summary_text)} chars, "
                f"Tokens used: {response.total_tokens}"
            )
            
            return summary_text
            
        except LLMContextLengthError as e:
            logger.error(f"Transcript too long for LLM context: {e}")
            raise ValueError("Transcript is too long to process. Please try with a shorter transcript.")
        except (LLMRateLimitError, LLMNetworkError, LLMTimeoutError) as e:
            logger.error(f"LLM service error: {e}")
            raise RuntimeError(f"Failed to summarize transcript: {str(e)}")
        except Exception as e:
            logger.error(f"Unexpected error summarizing transcript: {e}", exc_info=True)
            raise RuntimeError(f"Failed to summarize transcript: {str(e)}")
