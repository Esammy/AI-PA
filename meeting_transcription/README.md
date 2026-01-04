# Meeting Transcription Feature

## Overview

Real-time meeting transcription using AssemblyAI Realtime API with WebSocket streaming. Audio is streamed directly from the frontend to AssemblyAI without saving files locally.

## Architecture

```
Frontend (MediaRecorder)
  ↓ WebSocket (binary audio chunks)
Django Channels Consumer
  ↓ WebSocket
AssemblyAI Realtime API
  ↓ Real-time transcriptions
Django Channels Consumer
  ↓ WebSocket
Frontend (real-time display)
  ↓ On stop
Database (final transcript saved)
```

## Components

### Backend

1. **WebSocket Consumer** (`consumers.py`)
   - Authenticates connections using HMAC-signed tokens
   - Streams audio chunks to AssemblyAI Realtime API
   - Forwards transcriptions to frontend in real-time
   - Saves final transcript when meeting ends

2. **WebSocket Routing** (`routing.py`)
   - Routes `/ws/meeting/` to `MeetingTranscriptionConsumer`

3. **Models** (`models.py`)
   - `Meeting`: Tenant-aware meeting record with final transcript
   - `TranscriptSegment`: Individual transcript segments for audit trail

4. **Authentication** (`auth.py`)
   - HMAC-signed token generation and verification for WebSocket connections

5. **MeetingTool** (`tools/meeting_tool.py`)
   - Tool for boss chat agent to access meeting transcriptions
   - Methods: `list_meetings`, `get_meeting_transcript`, `search_meetings`, `get_recent_meetings`

### Frontend

The frontend should connect to the WebSocket endpoint and stream audio chunks. The existing hooks in `frontend/hooks/useRealTimeTranscription.ts` should work with this implementation.

## Configuration

### Environment Variables

Add to your `.env` file:

```bash
# AssemblyAI API Key
ASSEMBLYAI_API_KEY=your_assemblyai_api_key_here

# WebSocket Token Configuration (optional, defaults shown)
WS_TOKEN_SECRET=your_secret_key  # Defaults to DJANGO_SECRET_KEY
WS_TOKEN_LIFETIME_SECONDS=120    # Token expires in 120 seconds
```

### Settings

The following settings are automatically configured in `settings.py`:

- `ASGI_APPLICATION = 'ai_assistant.asgi.application'`
- `CHANNEL_LAYERS` with InMemoryChannelLayer (for development)
- `meeting_transcription` added to `INSTALLED_APPS`

### Production Considerations

For production, consider:

1. **Channel Layers**: Replace `InMemoryChannelLayer` with Redis:
   ```python
   CHANNEL_LAYERS = {
       'default': {
           'BACKEND': 'channels_redis.core.RedisChannelLayer',
           'CONFIG': {
               "hosts": [('127.0.0.1', 6379)],
           },
       },
   }
   ```

2. **ASGI Server**: Use Daphne or Uvicorn instead of Django's development server:
   ```bash
   daphne -b 0.0.0.0 -p 8000 ai_assistant.asgi:application
   ```

## API Endpoints

### WebSocket Token

**GET** `/api/v1/minutes/ws-token/`

Get a short-lived HMAC-signed token for WebSocket authentication.

**Authentication**: Required (JWT)

**Response**:
```json
{
  "token": "base64url_payload.signature",
  "expires_in": 120,
  "expires_at": "2024-01-01T12:34:56Z"
}
```

### WebSocket Connection

**WebSocket** `ws://your-domain/ws/meeting/?ws_token=<token>&title=<meeting_title>`

Connect to the WebSocket endpoint with:
- `ws_token`: Token from `/api/v1/minutes/ws-token/`
- `title`: Optional meeting title (defaults to "Untitled Meeting")

**Message Types (Client → Server)**:
- `{"type": "start"}` - Start recording
- `{"type": "stop"}` - Stop recording and save transcript
- `{"type": "ping"}` - Keepalive ping
- Binary data - Audio chunks (PCM, 16kHz, mono, 16-bit)

**Message Types (Server → Client)**:
- `{"type": "connection", "status": "connected", "meeting_id": "uuid"}` - Connection confirmed
- `{"type": "transcript", "text": "...", "is_final": false}` - Interim transcription
- `{"type": "transcript", "text": "...", "is_final": true}` - Final transcription segment
- `{"type": "transcript_saved", "meeting_id": "uuid"}` - Transcript saved successfully
- `{"type": "error", "message": "..."}` - Error occurred

## Usage

### Frontend Integration

1. Get WebSocket token:
   ```typescript
   const response = await fetch('/api/v1/minutes/ws-token/');
   const { token } = await response.json();
   ```

2. Connect to WebSocket:
   ```typescript
   const ws = new WebSocket(`ws://your-domain/ws/meeting/?ws_token=${token}&title=My Meeting`);
   ```

3. Start recording:
   ```typescript
   ws.send(JSON.stringify({ type: 'start' }));
   ```

4. Send audio chunks:
   ```typescript
   // From MediaRecorder or AudioContext
   ws.send(audioChunk); // Binary data
   ```

5. Stop recording:
   ```typescript
   ws.send(JSON.stringify({ type: 'stop' }));
   ```

### Boss Chat Agent

The boss chat agent can now access meeting transcriptions:

```python
# The agent can use the meeting tool automatically
# Example queries:
# - "What was discussed in the meeting yesterday?"
# - "Show me recent meeting transcripts"
# - "Search meetings for 'budget discussion'"
```

The `MeetingTool` is automatically available to the `BossChatAgent` with the following methods:
- `list_meetings(limit=10, offset=0)`
- `get_meeting_transcript(meeting_id, include_segments=False)`
- `search_meetings(query, limit=10)`
- `get_recent_meetings(days=7, limit=5)`

## Audio Format Requirements

AssemblyAI Realtime API expects:
- **Format**: PCM (raw audio)
- **Sample Rate**: 16000 Hz
- **Channels**: Mono (1 channel)
- **Bit Depth**: 16-bit

The frontend should convert browser audio (typically WebM/Opus) to this format before sending.

## Database

### Meeting Model

- `id`: UUID (primary key)
- `tenant`: ForeignKey to Tenant (multi-tenant isolation)
- `title`: Meeting title
- `owner`: Optional ForeignKey to TenantUser
- `started_at`: DateTime when meeting started
- `ended_at`: DateTime when meeting ended
- `final_transcript`: Complete transcript text
- `assemblyai_session_id`: AssemblyAI session ID for reference
- `metadata`: JSON field for additional data

### TranscriptSegment Model

- `id`: UUID (primary key)
- `meeting`: ForeignKey to Meeting
- `type`: 'interim' or 'final'
- `text`: Segment text
- `start_time`: Optional timestamp
- `end_time`: Optional timestamp
- `speaker`: Optional speaker label
- `sequence`: Sequence number
- `raw`: JSON field for raw AssemblyAI data

## Error Handling

The consumer handles:
- Invalid or expired tokens
- Tenant not found
- AssemblyAI connection failures
- Audio streaming errors
- Database save errors

All errors are sent to the frontend as JSON messages with `type: 'error'`.

## Testing

1. **Start Django server with ASGI**:
   ```bash
   daphne ai_assistant.asgi:application
   # or
   python manage.py runserver  # Development only
   ```

2. **Test WebSocket connection**:
   - Get token from `/api/v1/minutes/ws-token/`
   - Connect to WebSocket endpoint
   - Send start message
   - Stream audio chunks
   - Verify transcriptions are received
   - Send stop message
   - Verify final transcript is saved

## Notes

- Audio is not saved locally - it's streamed directly to AssemblyAI
- Final transcript is only saved when meeting ends (stop message or disconnect)
- Multi-tenant isolation is enforced at the database level
- WebSocket tokens expire after 120 seconds (configurable)
- The `assembly_ai_sdk.py` file is a reference only and should be deleted

