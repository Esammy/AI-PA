"""
WebSocket consumer for streaming boss chat responses using LangChain + Groq.
"""
import json
import logging
from typing import Any, Dict

from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth import get_user_model
from django.utils import timezone

from llm.factory import LLMProviderFactory
from agents.boss_chat_agent import BossChatAgent
from tenancy.models import Tenant

logger = logging.getLogger(__name__)
User = get_user_model()


class StreamingCallbackHandler:
    """Custom callback to stream tokens via WebSocket."""
    
    def __init__(self, websocket_consumer):
        self.consumer = websocket_consumer
        self.tokens = []
    
    async def on_llm_new_token(self, token: str, **kwargs: Any) -> None:
        """Send each token as it arrives."""
        self.tokens.append(token)
        await self.consumer.send(text_data=json.dumps({
            'type': 'stream_token',
            'token': token,
            'full_text': ''.join(self.tokens),
        }))
    
    async def on_llm_end(self, response, **kwargs: Any) -> None:
        """Signal streaming complete."""
        await self.consumer.send(text_data=json.dumps({
            'type': 'stream_complete',
            'full_text': ''.join(self.tokens),
        }))


class BossChatStreamingConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for streaming boss chat responses."""
    
    async def connect(self):
        """Handle WebSocket connection."""
        # Get user from scope (set by AuthMiddlewareStack)
        self.user = self.scope.get('user')
        if not self.user or not self.user.is_authenticated:
            await self.close(code=4001)  # Unauthorized
            return
        
        # Get tenant from user
        try:
            self.tenant = Tenant.objects.get(owner=self.user)
        except Tenant.DoesNotExist:
            logger.warning(f"Tenant not found for user {self.user.id}")
            await self.close(code=4002)  # Tenant not found
            return
        
        await self.accept()
        logger.info(f"WebSocket connected for user {self.user.id}, tenant {self.tenant.id}")
    
    async def disconnect(self, close_code):
        """Handle WebSocket disconnection."""
        logger.info(f"WebSocket disconnected: {close_code}")
    
    async def receive(self, text_data):
        """Handle incoming messages from client."""
        try:
            data = json.loads(text_data)
            user_message = data.get('message', '')
            conversation_id = data.get('conversation_id')
            
            if not user_message:
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error': 'Message is required',
                }))
                return
            
            # Send acknowledgment
            await self.send(text_data=json.dumps({
                'type': 'ack',
                'message': 'Processing your request...',
            }))
            
            # Process with streaming
            await self.process_with_streaming(user_message, conversation_id)
            
        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error': 'Invalid JSON format',
            }))
        except Exception as e:
            logger.error(f"Error processing message: {e}", exc_info=True)
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error': str(e),
            }))
    
    async def process_with_streaming(self, user_message: str, conversation_id: str = None):
        """Process message and stream LLM response."""
        try:
            # Initialize boss chat agent
            agent = BossChatAgent(
                tenant=self.tenant,
                conversation_id=conversation_id
            )
            
            # Get conversation history
            conversation_history = agent._get_conversation_history()
            
            # Build system prompt
            system_prompt = agent._build_system_prompt()
            
            # Get LLM provider with streaming support
            provider = LLMProviderFactory.get_provider_with_fallback()
            if not provider:
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error': 'LLM provider not available',
                }))
                return
            
            # Build messages for LLM
            messages = []
            for msg in conversation_history[-10:]:  # Last 10 for context
                messages.append(f"{msg['role'].title()}: {msg['content']}")
            messages.append(f"User: {user_message}")
            context = "\n".join(messages)
            
            # Stream response using async streaming
            tokens = []
            try:
                # Use async streaming if available
                if hasattr(provider, 'astream'):
                    async for chunk in provider.astream(
                        prompt=context,
                        system_prompt=system_prompt,
                        temperature=0.7,
                    ):
                        if chunk and chunk.content:
                            tokens.append(chunk.content)
                            await self.send(text_data=json.dumps({
                                'type': 'stream_token',
                                'token': chunk.content,
                                'full_text': ''.join(tokens),
                            }))
                else:
                    # Fallback to non-streaming
                    response = await provider.agenerate(
                        prompt=context,
                        system_prompt=system_prompt,
                        temperature=0.7,
                    )
                    full_text = response.content
                    # Simulate streaming by sending chunks
                    chunk_size = 10
                    for i in range(0, len(full_text), chunk_size):
                        chunk = full_text[i:i+chunk_size]
                        tokens.append(chunk)
                        await self.send(text_data=json.dumps({
                            'type': 'stream_token',
                            'token': chunk,
                            'full_text': ''.join(tokens),
                        }))
                        # Small delay to simulate streaming
                        import asyncio
                        await asyncio.sleep(0.01)
                
                # Send completion signal
                full_text = ''.join(tokens)
                await self.send(text_data=json.dumps({
                    'type': 'stream_complete',
                    'full_text': full_text,
                }))
                
                # Update conversation (non-blocking)
                try:
                    agent._update_conversation(user_message, full_text)
                except Exception as e:
                    logger.warning(f"Failed to update conversation: {e}")
                
            except Exception as e:
                logger.error(f"Streaming error: {e}", exc_info=True)
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'error': f"Streaming failed: {str(e)}",
                }))
        
        except Exception as e:
            logger.error(f"Error in process_with_streaming: {e}", exc_info=True)
            await self.send(text_data=json.dumps({
                'type': 'error',
                'error': str(e),
            }))

