# Meeting Minutes App

Meeting recording, transcription, and intelligent minutes generation feature for AI-PA.

## Features

- 🎤 **Recording Control**: Start/stop recording via Boss Chat Agent or UI
- 📝 **Transcription**: Automatic word-for-word transcription using OpenAI Whisper
- 📄 **Minutes Generation**: LLM-powered structured minutes generation
- 💾 **Storage**: Local storage (S3-ready design)
- 📊 **Progress Tracking**: Real-time status updates with progress bars
- 🗑️ **Auto-cleanup**: Automatic audio file deletion after 48 hours

## Architecture

### Models

- **MeetingRecording**: Tracks recording sessions
- **Transcription**: Word-for-word transcription
- **MeetingMinutes**: Structured minutes documents
- **ProcessingStatus**: Real-time processing status tracking

### Services

- **StorageService**: File storage abstraction (local/S3)
- **RecordingService**: Recording session management
- **TranscriptionService**: Audio transcription (Whisper API)
- **MinutesGenerator**: LLM-based minutes generation

### Tools

- **RecordingTool**: BossChatAgent integration for recording control

### Agents

- **MinutesAgent**: Generates structured minutes from transcriptions

## Usage

### Via Boss Chat Agent

```
User: "Start recording"
Agent: "🎤 Recording started successfully! You can see the recording status in the Minutes tab."

User: "Stop recording"
Agent: "⏹ Recording stopped successfully! Duration: 15m 30s. Transcription and minutes generation are now in progress."
```

### Via API

```python
# Start recording
POST /api/v1/minutes/recordings/start/

# Stop recording
POST /api/v1/minutes/recordings/stop/

# Get status
GET /api/v1/minutes/recordings/status/?recording_id=<uuid>

# Upload audio
POST /api/v1/minutes/recordings/<uuid>/upload/

# List minutes
GET /api/v1/minutes/minutes/

# Download transcription
GET /api/v1/minutes/minutes/<recording_id>/transcription/

# Download minutes
GET /api/v1/minutes/minutes/<minutes_id>/download/?format=markdown
```

## Configuration

Add to your `.env` file:

```env
# Storage
MINUTES_STORAGE_BACKEND=local
MINUTES_LOCAL_PATH=media/recordings/

# Transcription (OpenAI Whisper)
TRANSCRIPTION_SERVICE=whisper
WHISPER_MODEL=whisper-1
OPENAI_API_KEY=your-openai-api-key

# Minutes Generation
MINUTES_LLM_PROVIDER=groq
MINUTES_LLM_MODEL=llama-3.1-8b-instant

# Retention
MINUTES_AUDIO_RETENTION_HOURS=48
```

## Workflow

1. **Start Recording**: User starts recording via chat or UI
2. **Upload Audio**: Audio chunks uploaded to storage
3. **Stop Recording**: Recording stopped, processing begins
4. **Transcribe**: Background task transcribes audio
5. **Generate Minutes**: LLM generates structured minutes
6. **Cleanup**: Audio deleted after 48 hours

## Future Enhancements

- [ ] S3 storage backend
- [ ] Speaker diarization
- [ ] Real-time transcription
- [ ] PDF/HTML export formats
- [ ] Celery integration
- [ ] WebSocket for real-time updates

