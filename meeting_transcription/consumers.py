"""
WebSocket consumer for real-time meeting transcription using AssemblyAI SDK.

This consumer:
- Authenticates WebSocket connections using HMAC-signed tokens
- Uses AssemblyAI StreamingClient SDK to handle transcription
- Streams audio chunks from frontend to AssemblyAI
- Forwards real-time transcriptions back to frontend
- Saves final transcript when meeting ends
"""
import json
import logging
import asyncio
import queue
import threading
from urllib.parse import parse_qs
from typing import Optional

from channels.generic.websocket import AsyncWebsocketConsumer
from django.utils import timezone
from django.db import transaction

from .models import Meeting, TranscriptSegment
from .auth import verify_ws_token
from tenancy.models import Tenant

logger = logging.getLogger(__name__)


class MeetingTranscriptionConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for real-time meeting transcription."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tenant: Optional[Tenant] = None
        self.meeting: Optional[Meeting] = None
        self.assemblyai_client = None  # AssemblyAI StreamingClient
        # Bounded so a stalled consumer can't grow memory without limit.
        self.audio_queue = queue.Queue(maxsize=500)  # Queue for audio chunks from frontend
        self.assemblyai_thread = None  # Thread running the SDK
        self.full_transcript_parts = []
        self.is_recording = False
        self.sequence_counter = 0
        self._loop = None  # Event loop for sending messages from thread

    async def connect(self):
        """Handle WebSocket connection with token authentication."""
        try:
            # Extract token from query string
            query_string = self.scope.get('query_string', b'').decode('ascii')
            qs = parse_qs(query_string)
            token = (qs.get('ws_token') or [None])[0]
            
            if not token:
                logger.warning("WebSocket connection rejected: no token provided")
                await self.close(code=4001)  # Unauthorized
                return

            # Verify token and extract tenant
            try:
                payload = verify_ws_token(token, consume=True)
                tenant_id = payload.get('tenant')
                
                if not tenant_id:
                    logger.warning("WebSocket connection rejected: no tenant in token")
                    await self.close(code=4002)  # Invalid token
                    return

                # Get tenant - use database_sync_to_async for proper async handling
                # Note: tenant_id in token is external_id (set by middleware), not UUID id
                from channels.db import database_sync_to_async
                
                @database_sync_to_async
                def get_tenant(tenant_id):
                    """Get tenant by external_id (token contains external_id, not UUID id)."""
                    try:
                        # Token contains external_id (set by middleware), not UUID id
                        # Try external_id first (most likely)
                        tenant = Tenant.objects.get(external_id=str(tenant_id))
                        logger.debug(f"Found tenant by external_id: {tenant.id} (slug: {tenant.slug})")
                        return tenant
                    except Tenant.DoesNotExist:
                        # Fallback: try by UUID id in case token format changes
                        try:
                            # Convert to UUID if it looks like one
                            import uuid as uuid_lib
                            if isinstance(tenant_id, str) and len(tenant_id) == 36:
                                try:
                                    uuid_id = uuid_lib.UUID(tenant_id)
                                    tenant = Tenant.objects.get(id=uuid_id)
                                    logger.debug(f"Found tenant by UUID id: {tenant.id} (slug: {tenant.slug})")
                                    return tenant
                                except (ValueError, Tenant.DoesNotExist):
                                    pass
                            
                            logger.warning(f"Tenant not found by external_id or id: {tenant_id}")
                            # Log available tenants for debugging (first 5)
                            all_tenants = list(Tenant.objects.values_list('id', 'external_id', 'slug')[:5])
                            logger.debug(f"Available tenants (first 5): {all_tenants}")
                            return None
                        except Exception as e:
                            logger.error(f"Error looking up tenant: {e}", exc_info=True)
                            return None
                
                self.tenant = await get_tenant(tenant_id)
                if not self.tenant:
                    logger.error(f"WebSocket connection rejected: tenant {tenant_id} not found in database")
                    await self.close(code=4003)  # Tenant not found
                    return
                
                logger.info(f"WebSocket connection: tenant resolved - {self.tenant.slug} ({self.tenant.id})")

                # Extract meeting title from query string (optional, can be sent after connection)
                title = (qs.get('title') or [None])[0] or "Untitled Meeting"

                # Create meeting record - use database_sync_to_async
                from channels.db import database_sync_to_async
                from django.utils import timezone as django_timezone
                
                @database_sync_to_async
                def create_meeting(tenant, title):
                    return Meeting.objects.create(
                        tenant=tenant,
                        title=title,
                        started_at=django_timezone.now(),
                    )
                
                self.meeting = await create_meeting(self.tenant, title)

                # Accept WebSocket connection
                await self.accept()

                # Store event loop for sending messages from thread
                self._loop = asyncio.get_event_loop()

                # Connect to AssemblyAI using SDK
                await self._connect_to_assemblyai()

                # Send connection confirmation
                await self.send(text_data=json.dumps({
                    'type': 'connection',
                    'status': 'connected',
                    'meeting_id': str(self.meeting.id),
                    'message': 'Connected to transcription service',
                }))

                logger.info(f"WebSocket connected for meeting {self.meeting.id} (tenant: {self.tenant.id})")

            except ValueError as e:
                logger.warning(f"WebSocket token verification failed: {e}")
                await self.close(code=4002)  # Invalid token
            except Exception as e:
                logger.error(f"WebSocket connection error: {e}", exc_info=True)
                await self.close(code=4004)  # Internal error

        except Exception as e:
            logger.error(f"Unexpected error in connect: {e}", exc_info=True)
            await self.close(code=4004)

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection - save final transcript."""
        logger.info(f"WebSocket disconnecting (code: {close_code}) for meeting {self.meeting.id if self.meeting else 'unknown'}")

        # Stop AssemblyAI client gracefully (but don't let errors prevent saving)
        try:
            if self.assemblyai_client:
                try:
                    # Signal stream to stop
                    try:
                        self.audio_queue.put_nowait(None)
                    except queue.Full:
                        pass  # disconnect(terminate=True) below stops the stream anyway
                    # Disconnect client
                    await asyncio.to_thread(self.assemblyai_client.disconnect, terminate=True)
                    logger.info("[ASSEMBLYAI] Disconnected from AssemblyAI SDK")
                except Exception as e:
                    logger.warning(f"Error disconnecting AssemblyAI client: {e}")

            # Wait for thread to finish (with timeout)
            if self.assemblyai_thread and self.assemblyai_thread.is_alive():
                await asyncio.to_thread(self.assemblyai_thread.join, 2.0)
        except Exception as e:
            logger.warning(f"Error stopping AssemblyAI client/thread: {e}", exc_info=True)
            # Continue anyway - we still need to save the transcript

        # CRITICAL: Always save final transcript, even if AssemblyAI cleanup failed
        # This ensures ended_at is set so the frontend shows "completed" instead of "processing"
        if self.meeting:
            try:
                await self._save_final_transcript()
            except Exception as e:
                logger.error(f"CRITICAL: Failed to save final transcript for meeting {self.meeting.id}: {e}", exc_info=True)
                # Even if saving fails, try to at least mark the meeting as ended
                try:
                    from channels.db import database_sync_to_async
                    from django.utils import timezone as django_timezone
                    
                    @database_sync_to_async
                    def mark_meeting_ended(meeting_id):
                        meeting = Meeting.objects.get(id=meeting_id)
                        if not meeting.ended_at:
                            meeting.ended_at = django_timezone.now()
                            meeting.save(update_fields=['ended_at'])
                            logger.info(f"[SAVE] Marked meeting {meeting_id} as ended (even though transcript save failed)")
                    
                    await mark_meeting_ended(self.meeting.id)
                except Exception as e2:
                    logger.error(f"CRITICAL: Failed to even mark meeting as ended: {e2}", exc_info=True)

    async def receive(self, text_data=None, bytes_data=None):
        """Handle incoming WebSocket messages."""
        try:
            if text_data:
                # Handle text messages (control messages)
                data = json.loads(text_data)
                # Support both 'type' and 'action' fields for compatibility
                message_type = data.get('type') or data.get('action')

                if message_type == 'start':
                    # Start recording
                    self.is_recording = True
                    logger.info(f"Recording started for meeting {self.meeting.id}")
                    await self.send(text_data=json.dumps({
                        'type': 'started',
                        'meeting_id': str(self.meeting.id),
                        'message': 'Recording started',
                    }))

                elif message_type in ('stop', 'stop_recording', 'stop_session'):
                    # Stop recording and save
                    logger.info(f"Received stop message: {message_type}")
                    logger.info(f"[STOP] Current full_transcript_parts count: {len(self.full_transcript_parts)}")
                    logger.info(f"[STOP] Current full_transcript_parts content: {self.full_transcript_parts}")
                    self.is_recording = False
                    
                    # Give a small delay to ensure any pending transcript events are processed
                    import asyncio
                    await asyncio.sleep(0.5)
                    
                    # Disconnect AssemblyAI client gracefully (but don't let errors prevent saving)
                    try:
                        if self.assemblyai_client:
                            try:
                                # Signal stream to stop
                                try:
                                    self.audio_queue.put_nowait(None)
                                except queue.Full:
                                    pass  # disconnect(terminate=True) below stops the stream anyway
                                # Disconnect client
                                await asyncio.to_thread(self.assemblyai_client.disconnect, terminate=True)
                                logger.info("[ASSEMBLYAI] Disconnected from AssemblyAI SDK")
                                # Clear it so later audio frames don't
                                # auto-restart "recording" into a queue that
                                # nothing consumes, and disconnect() doesn't
                                # disconnect twice.
                                self.assemblyai_client = None
                                self.is_recording = False
                            except Exception as e:
                                logger.warning(f"Error disconnecting AssemblyAI client: {e}")
                    except Exception as e:
                        logger.warning(f"Error during AssemblyAI cleanup: {e}")
                    
                    # Wait a bit more for any final transcript events
                    await asyncio.sleep(0.5)
                    logger.info(f"[STOP] After delays, full_transcript_parts count: {len(self.full_transcript_parts)}")
                    
                    # CRITICAL: Always save final transcript, even if AssemblyAI cleanup failed
                    # This ensures ended_at is set so the frontend shows "completed" instead of "processing"
                    try:
                        await self._save_final_transcript()
                    except Exception as e:
                        logger.error(f"CRITICAL: Failed to save final transcript in stop handler: {e}", exc_info=True)
                        # Even if saving fails, try to at least mark the meeting as ended
                        try:
                            from channels.db import database_sync_to_async
                            from django.utils import timezone as django_timezone
                            
                            @database_sync_to_async
                            def mark_meeting_ended(meeting_id):
                                meeting = Meeting.objects.get(id=meeting_id)
                                if not meeting.ended_at:
                                    meeting.ended_at = django_timezone.now()
                                    meeting.save(update_fields=['ended_at'])
                                    logger.info(f"[SAVE] Marked meeting {meeting_id} as ended (even though transcript save failed)")
                            
                            await mark_meeting_ended(self.meeting.id)
                        except Exception as e2:
                            logger.error(f"CRITICAL: Failed to even mark meeting as ended: {e2}", exc_info=True)
                    
                    try:
                        await self.send(text_data=json.dumps({
                            'type': 'stopped',
                            'meeting_id': str(self.meeting.id),
                            'message': 'Recording stopped and transcript saved',
                        }))
                    except Exception as e:
                        logger.debug(f"Could not send stopped message (WebSocket may be closed): {e}")

                elif message_type == 'ping':
                    # Keepalive ping
                    await self.send(text_data=json.dumps({'type': 'pong'}))

            elif bytes_data:
                # Handle binary audio data
                # Auto-start recording if we receive audio and AssemblyAI is connected
                streaming = bool(
                    self.assemblyai_client
                    and self.assemblyai_thread
                    and self.assemblyai_thread.is_alive()
                )
                if not self.is_recording and streaming:
                    logger.info("Auto-starting recording on first audio chunk")
                    self.is_recording = True
                    await self.send(text_data=json.dumps({
                        'type': 'started',
                        'meeting_id': str(self.meeting.id) if self.meeting else None,
                        'message': 'Recording started',
                    }))
                
                if self.is_recording and streaming:
                    # Put audio chunk in queue for AssemblyAI SDK to consume
                    # Note: Frontend sends WebM/Opus, but AssemblyAI SDK expects PCM
                    # The SDK should handle conversion, but we may need to convert
                    try:
                        # For now, put raw bytes in queue
                        # TODO: May need to convert WebM to PCM if SDK doesn't handle it
                        logger.debug(f"[AUDIO] Queueing {len(bytes_data)} bytes for AssemblyAI")
                        self.audio_queue.put_nowait(bytes_data)
                    except queue.Full:
                        logger.warning("[AUDIO] Audio queue full; dropping chunk")
                    except Exception as e:
                        logger.error(f"Error queueing audio: {e}")
                        await self.send(text_data=json.dumps({
                            'type': 'error',
                            'message': f'Failed to queue audio: {str(e)}',
                        }))
                elif not self.is_recording:
                    logger.debug("Received audio but recording is not active")

        except json.JSONDecodeError as e:
            logger.warning(f"Invalid JSON in WebSocket message: {e}")
        except Exception as e:
            logger.error(f"Error handling WebSocket message: {e}", exc_info=True)
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': f'Error processing message: {str(e)}',
            }))

    async def _connect_to_assemblyai(self):
        """Connect to AssemblyAI using the official SDK."""
        from django.conf import settings
        import assemblyai as aai
        from assemblyai.streaming.v3 import (
            StreamingClient,
            StreamingClientOptions,
            StreamingParameters,
            StreamingEvents,
            BeginEvent,
            TurnEvent,
            TerminationEvent,
            StreamingError,
        )

        api_key = getattr(settings, 'ASSEMBLYAI_API_KEY', None)
        if not api_key:
            logger.error("ASSEMBLYAI_API_KEY not configured")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Transcription service not configured',
            }))
            return

        try:
            # Create AssemblyAI StreamingClient (synchronous SDK)
            client = StreamingClient(
                StreamingClientOptions(
                    api_key=api_key,
                    api_host="streaming.assemblyai.com",
                )
            )

            # Set up event handlers
            # Note: SDK calls handlers with (client, event) signature
            def on_begin(client, event: BeginEvent):
                logger.info(f"[ASSEMBLYAI] Session started: {event.id}")
                if self.meeting:
                    # Update meeting with session ID
                    from channels.db import database_sync_to_async
                    @database_sync_to_async
                    def update_session_id(meeting_id, session_id):
                        Meeting.objects.filter(id=meeting_id).update(
                            assemblyai_session_id=session_id
                        )
                    asyncio.run_coroutine_threadsafe(
                        update_session_id(self.meeting.id, event.id),
                        self._loop
                    )
                
                # Send ready message to frontend
                asyncio.run_coroutine_threadsafe(
                    self.send(text_data=json.dumps({
                        'type': 'ready',
                        'message': 'Transcription service ready',
                        'session_id': event.id,
                        'meeting_id': str(self.meeting.id) if self.meeting else None,
                    })),
                    self._loop
                )

            def on_turn(client, event: TurnEvent):
                # Only process when turn is complete AND formatted (final result)
                # This matches the SDK sample behavior - only show formatted final transcripts
                if event.end_of_turn and event.turn_is_formatted and event.transcript:
                    transcript_text = event.transcript.strip()
                    if transcript_text:
                        logger.info(f"[TRANSCRIPTION] Final formatted: {transcript_text}")
                        
                        # Get speaker label if available (for diarization)
                        speaker_label = None
                        if hasattr(event, 'speaker') and event.speaker:
                            speaker_label = event.speaker
                        elif hasattr(event, 'speaker_label') and event.speaker_label:
                            speaker_label = event.speaker_label
                        
                        # Add to full transcript
                        self.full_transcript_parts.append(transcript_text)
                        logger.debug(f"[TRANSCRIPTION] Added to full_transcript_parts. Total segments: {len(self.full_transcript_parts)}")
                        
                        # Save to database
                        if self.meeting:
                            from channels.db import database_sync_to_async
                            
                            # Capture current sequence counter value for this segment
                            current_sequence = self.sequence_counter
                            
                            @database_sync_to_async
                            def save_segment(meeting, text, speaker, seq):
                                TranscriptSegment.objects.create(
                                    meeting=meeting,
                                    type=TranscriptSegment.TYPE_FINAL,
                                    text=text,
                                    speaker=speaker or '',
                                    sequence=seq,
                                )
                            
                            asyncio.run_coroutine_threadsafe(
                                save_segment(self.meeting, transcript_text, speaker_label, current_sequence),
                                self._loop
                            )
                            
                            # Increment sequence counter after scheduling the save
                            self.sequence_counter += 1
                        
                        # Send to frontend
                        # Frontend expects 'final_transcript' type, not 'transcript' with is_final
                        message = {
                            'type': 'final_transcript',
                            'text': transcript_text,
                        }
                        # Add speaker if available
                        if speaker_label:
                            message['speaker'] = speaker_label
                        
                        logger.debug(f"[FRONTEND] Sending final transcript message: {json.dumps(message)}")
                        asyncio.run_coroutine_threadsafe(
                            self.send(text_data=json.dumps(message)),
                            self._loop
                        )
                
                # Request formatting for next turn if not already formatted
                if event.end_of_turn and not event.turn_is_formatted:
                    from assemblyai.streaming.v3 import StreamingSessionParameters
                    params = StreamingSessionParameters(format_turns=True)
                    client.set_params(params)

            def on_terminated(client, event: TerminationEvent):
                logger.info(f"[ASSEMBLYAI] Session terminated: {event.audio_duration_seconds} seconds processed")
                # Save final transcript
                asyncio.run_coroutine_threadsafe(
                    self._save_final_transcript(),
                    self._loop
                )

            def on_error(client, error: StreamingError):
                logger.error(f"[ASSEMBLYAI] Error: {error}")
                asyncio.run_coroutine_threadsafe(
                    self.send(text_data=json.dumps({
                        'type': 'error',
                        'message': f'Transcription error: {error}',
                    })),
                    self._loop
                )

            # Register event handlers
            client.on(StreamingEvents.Begin, on_begin)
            client.on(StreamingEvents.Turn, on_turn)
            client.on(StreamingEvents.Termination, on_terminated)
            client.on(StreamingEvents.Error, on_error)

            # Connect with parameters
            # Enable speaker diarization (speaker_labels) for multi-speaker detection
            # client.connect() is a blocking network handshake; run it off the
            # event loop so other WebSockets on this worker don't freeze.
            await asyncio.to_thread(
                client.connect,
                StreamingParameters(
                    sample_rate=16000,
                    format_turns=True,
                    speaker_labels=True,  # Enable speaker diarization
                ),
            )

            self.assemblyai_client = client

            # Create custom audio stream that reads from our queue
            audio_stream = self._create_audio_stream()

            # Start streaming in a separate thread (SDK is synchronous)
            def run_streaming():
                try:
                    logger.info("[ASSEMBLYAI] Starting audio stream...")
                    client.stream(audio_stream)
                except Exception as e:
                    logger.error(f"[ASSEMBLYAI] Streaming error: {e}", exc_info=True)
                    asyncio.run_coroutine_threadsafe(
                        self.send(text_data=json.dumps({
                            'type': 'error',
                            'message': f'Streaming error: {str(e)}',
                        })),
                        self._loop
                    )

            self.assemblyai_thread = threading.Thread(target=run_streaming, daemon=True)
            self.assemblyai_thread.start()

            logger.info(f"[ASSEMBLYAI] Connected to AssemblyAI SDK for meeting {self.meeting.id}")

        except Exception as e:
            logger.error(f"Failed to initialize AssemblyAI SDK: {e}", exc_info=True)
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': f'Failed to initialize transcription service: {str(e)}',
            }))

    def _create_audio_stream(self):
        """Create a custom audio stream that reads from the queue."""
        class QueueAudioStream:
            """Audio stream that reads from queue (for AssemblyAI SDK)."""
            def __init__(self, audio_queue, sample_rate=16000):
                self.audio_queue = audio_queue
                self.sample_rate = sample_rate
                self._closed = False
                # Buffer to accumulate audio chunks
                # AssemblyAI expects chunks between 50-1000ms
                # At 16kHz, 1 second = 32000 bytes (16-bit samples)
                # So 50ms = 1600 bytes, 1000ms = 32000 bytes
                self._buffer = bytearray()
                self._min_chunk_size = 1600  # ~50ms at 16kHz, 16-bit mono

            def __iter__(self):
                return self

            def __next__(self):
                if self._closed:
                    raise StopIteration
                
                # Keep reading from queue until we have enough data
                while len(self._buffer) < self._min_chunk_size:
                    try:
                        # Get audio chunk from queue (blocking with timeout)
                        chunk = self.audio_queue.get(timeout=0.1)
                        if chunk is None:  # Sentinel value to stop
                            self._closed = True
                            # Return any buffered data before stopping
                            if self._buffer:
                                result = bytes(self._buffer)
                                self._buffer.clear()
                                return result
                            raise StopIteration
                        
                        # Add chunk to buffer
                        if isinstance(chunk, bytes) and len(chunk) > 0:
                            self._buffer.extend(chunk)
                    except queue.Empty:
                        # If we have buffered data, return it
                        if len(self._buffer) >= self._min_chunk_size:
                            break
                        # Otherwise, wait a bit more (don't return empty bytes)
                        continue
                
                # Return a chunk from buffer (at least min_chunk_size)
                # But don't return more than ~1000ms (32000 bytes)
                chunk_size = min(len(self._buffer), 32000)
                result = bytes(self._buffer[:chunk_size])
                self._buffer = self._buffer[chunk_size:]
                return result

            def close(self):
                self._closed = True
                self.audio_queue.put(None)  # Sentinel to stop iteration

        return QueueAudioStream(self.audio_queue, sample_rate=16000)

    def _save_transcript_segment(self, text: str, is_interim: bool):
        """Save a transcript segment to database (synchronous method, called via database_sync_to_async)."""
        if not self.meeting:
            return

        try:
            with transaction.atomic():
                TranscriptSegment.objects.create(
                    meeting=self.meeting,
                    type=TranscriptSegment.TYPE_INTERIM if is_interim else TranscriptSegment.TYPE_FINAL,
                    text=text,
                    sequence=self.sequence_counter,
                )
                self.sequence_counter += 1
        except Exception as e:
            logger.error(f"Error saving transcript segment: {e}", exc_info=True)

    async def _save_final_transcript(self):
        """Save the complete final transcript to the meeting record."""
        if not self.meeting:
            logger.warning("Cannot save transcript: no meeting object")
            return

        try:
            # First, try to get transcript from saved segments (most reliable)
            from channels.db import database_sync_to_async
            from .models import TranscriptSegment
            from django.utils import timezone as django_timezone
            
            @database_sync_to_async
            def get_segments_text(meeting_id):
                segments = TranscriptSegment.objects.filter(
                    meeting_id=meeting_id,
                    type=TranscriptSegment.TYPE_FINAL
                ).order_by('sequence')
                text_parts = [seg.text.strip() for seg in segments if seg.text.strip()]
                return ' '.join(text_parts), len(text_parts)
            
            # Get transcript from database segments (most reliable source)
            final_text, segment_count = await get_segments_text(self.meeting.id)
            logger.info(f"[SAVE] Found {segment_count} segments in database for meeting {self.meeting.id}")
            
            # If no segments in DB, try memory
            if not final_text:
                final_text = ' '.join(self.full_transcript_parts) if self.full_transcript_parts else ''
                logger.info(f"[SAVE] Using memory transcript: {len(self.full_transcript_parts)} segments in memory, {len(final_text)} characters")
            
            logger.info(f"[SAVE] Final transcript to save: {len(final_text)} characters")
            logger.debug(f"[SAVE] Transcript preview (first 200 chars): {final_text[:200]}")

            # Update meeting record - use database_sync_to_async
            @database_sync_to_async
            def update_meeting_transcript(meeting_id, transcript_text):
                meeting = Meeting.objects.get(id=meeting_id)
                meeting.final_transcript = transcript_text
                meeting.ended_at = django_timezone.now()
                meeting.save(update_fields=['final_transcript', 'ended_at'])
                logger.info(f"[SAVE] Database update: saved {len(transcript_text)} characters to meeting {meeting_id}")
                logger.info(f"[SAVE] Meeting ended_at set to: {meeting.ended_at}")
                return True
            
            await update_meeting_transcript(self.meeting.id, final_text)

            logger.info(f"[SAVE] Successfully saved final transcript for meeting {self.meeting.id} ({len(final_text)} characters)")

            # Send confirmation message
            try:
                await self.send(text_data=json.dumps({
                    'type': 'transcript_saved',
                    'meeting_id': str(self.meeting.id),
                    'message': 'Transcript saved successfully',
                }))
            except Exception as e:
                # WebSocket might be closed, that's okay
                logger.debug(f"Could not send transcript_saved message (WebSocket may be closed): {e}")

        except Exception as e:
            logger.error(f"Error saving final transcript: {e}", exc_info=True)
            try:
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'message': f'Failed to save transcript: {str(e)}',
                }))
            except:
                pass  # WebSocket might be closed

