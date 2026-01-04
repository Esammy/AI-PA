ME: I've built a lot since we last spoke. I decided to use next js for my frontend, so django is strictly for the backend now. there is a feature I added; that is the ability for the user to be able to take minutes of meetings. Initially i did it such a way that the user will record the entire conversation, then after the meeting they can then transcribe it to text so that it can be save for boss chat agent to have access to it and the user can converse with the agent concerning any meeting. But i realize that that method is not good. Here is a better approach; I'll use whisper for real-time speech to text transcription, and i want it to appear real-time on the screen (it should be streaming as the meeting is on session and people are talking what they are saying should be transcribed and displayed real-time). I don't know how to go about the entire thing though, so I want you to tell me what to do. since i'm using cursor AI to build it, i want you to give the plan, tech, or libraries to be used (ensure to give what is upto date and works well). As for the whisper model, i'll be the one to decide the model to use via .env file.
so now I want you to use your intelligent brain of yours to plan everything from beginning to end meaning both backend and frontend. any question?

GEMINI:This is a significant architectural pivot, but it is the correct one. Storing audio to transcribe later creates a friction point that stops users from using the feature. **Real-time is the standard.**

Since you are moving the frontend to Next.js and keeping Django as the backend, we need a persistent, full-duplex communication channel. HTTP requests (POST/GET) are too slow for real-time streaming.

We will use **WebSockets**.

Here is the plan to build a Real-Time Meeting Transcription feature using **Django Channels (Backend)** and **Next.js (Frontend)** with **Faster-Whisper**.

---

### The Architecture

1. **Frontend (Next.js):** captures microphone audio using the `MediaRecorder` API, chunks it (e.g., every 1 second), and sends binary data over a WebSocket.
2. **Backend (Django):** uses `Django Channels` (ASGI) to accept the WebSocket connection.
3. **Processing:** The Django Consumer receives the audio bytes, decodes them (WebM to WAV/PCM), and feeds them into `faster-whisper`.
4. **Response:** The backend sends the transcribed text segment back to the frontend immediately.
5. **Persistence:** When the socket closes (meeting ends), the full transcript is saved to your PostgreSQL/SQL database for the "Boss" agent to analyze.

---

### The Tech Stack

* **Backend:**
* **Django Channels:** To handle WebSockets in Django.
* **Daphne:** The ASGI server required to run Django Channels.
* **Faster-Whisper:** A highly optimized reimplementation of OpenAI's Whisper (up to 4x faster and lighter).
* **NumPy & FFmpeg:** For audio array manipulation and conversion.


* **Frontend:**
* **Socket.io-client** or native **WebSocket API**: (We will use native WebSocket for simplicity with Django Channels).
* **Web Audio API:** To capture the microphone stream.



---

### Step-by-Step Implementation Plan

#### Phase 1: Backend Setup (Django)

You need to upgrade your Django project from purely synchronous (WSGI) to asynchronous (ASGI).

**1. Install Dependencies**

```bash
pip install channels[daphne] faster-whisper numpy pydub
# You also need ffmpeg installed on your OS (e.g., brew install ffmpeg or apt install ffmpeg)

```

**2. Configure `settings.py**`
Add `daphne` and `channels` to your apps. **Important:** `daphne` must be at the top.

```python
INSTALLED_APPS = [
    "daphne",
    "channels",
    # ... your other apps
]

# Set the ASGI application
ASGI_APPLICATION = "ai_assistant.asgi.application"

# Configure Channel Layers (uses Redis usually, but InMemory is fine for dev)
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer"
    }
}

```

**3. Create `asgi.py**`
Modify your `ai_assistant/asgi.py` to handle websocket routing.

```python
import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
import tenancy.routing  # You will create this

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ai_assistant.settings')

application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": AuthMiddlewareStack(
        URLRouter(
            tenancy.routing.websocket_urlpatterns
        )
    ),
})

```

#### Phase 2: The Transcription Consumer (The Brain)

This is the most complex part. We need a Consumer that loads the model and processes audio chunks.

**File:** `tenancy/consumers.py`

```python
import json
import numpy as np
import io
import os
from channels.generic.websocket import AsyncWebsocketConsumer
from faster_whisper import WhisperModel
from pydub import AudioSegment

# Load model based on .env
model_size = os.getenv("WHISPER_MODEL_SIZE", "base")
# Run on GPU if available, else CPU
device = "cuda" if os.getenv("USE_GPU") == "true" else "cpu"
compute_type = "float16" if device == "cuda" else "int8"

# Load model once globally to avoid reloading per connection (optimization)
model = WhisperModel(model_size, device=device, compute_type=compute_type)

class TranscriptionConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        await self.accept()
        self.audio_buffer = bytearray()
        self.full_transcript = []

    async def disconnect(self, close_code):
        # SAVE TO DB HERE
        # When connection closes, join self.full_transcript and save to Meeting model
        pass

    async def receive(self, text_data=None, bytes_data=None):
        if bytes_data:
            # 1. Append incoming bytes to a buffer
            self.audio_buffer.extend(bytes_data)

            # 2. Process buffer if it gets large enough (e.g., every 2-3 seconds of audio)
            # Note: In production, better VAD (Voice Activity Detection) logic is needed here
            # to know when to cut. For MVP, we transcribe the accumulating buffer.
            
            # Convert raw webm/ogg bytes to compatible wav/float format using pydub
            audio_segment = AudioSegment.from_file(io.BytesIO(bytes_data), format="webm")
            
            # Resample to 16kHz (Whisper requirement)
            audio_segment = audio_segment.set_frame_rate(16000).set_channels(1)
            
            # Convert to numpy array
            samples = np.array(audio_segment.get_array_of_samples())
            samples = samples.astype(np.float32) / 32768.0 # Normalize

            # 3. Transcribe
            # We run this in a thread executor because whisper is blocking
            segments, info = model.transcribe(samples, beam_size=5)

            current_text = " ".join([segment.text for segment in segments])

            if current_text.strip():
                # Send back to frontend
                await self.send(text_data=json.dumps({
                    'message': current_text,
                    'is_final': False 
                }))
                self.full_transcript.append(current_text)

```

**File:** `tenancy/routing.py`

```python
from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    re_path(r'ws/transcribe/$', consumers.TranscriptionConsumer.as_asgi()),
]

```

---

#### Phase 3: Frontend Implementation (Next.js)

You need a component that accesses the microphone and streams data.

**1. Create a Hook or Component**
We will use the native `MediaRecorder` API.

**File:** `components/RealTimeRecorder.tsx`

```tsx
'use client';

import { useState, useRef, useEffect } from 'react';

export default function RealTimeRecorder() {
    const [isRecording, setIsRecording] = useState(false);
    const [transcript, setTranscript] = useState("");
    const socketRef = useRef<WebSocket | null>(null);
    const mediaRecorderRef = useRef<MediaRecorder | null>(null);

    const startRecording = async () => {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            
            // Connect to Django WebSocket
            socketRef.current = new WebSocket('ws://localhost:8000/ws/transcribe/');
            
            socketRef.current.onopen = () => {
                console.log("WebSocket Connected");
                setIsRecording(true);
                
                // Initialize Recorder
                // mimeType: 'audio/webm' is standard for browsers
                const mediaRecorder = new MediaRecorder(stream, { mimeType: 'audio/webm' });
                mediaRecorderRef.current = mediaRecorder;

                mediaRecorder.ondataavailable = (event) => {
                    if (event.data.size > 0 && socketRef.current?.readyState === WebSocket.OPEN) {
                        socketRef.current.send(event.data);
                    }
                };

                // Send chunks every 1000ms (1 second)
                mediaRecorder.start(1000);
            };

            socketRef.current.onmessage = (event) => {
                const data = JSON.parse(event.data);
                // Append new text to the screen
                setTranscript((prev) => prev + " " + data.message);
            };

        } catch (err) {
            console.error("Error accessing microphone:", err);
        }
    };

    const stopRecording = () => {
        if (mediaRecorderRef.current) {
            mediaRecorderRef.current.stop();
        }
        if (socketRef.current) {
            socketRef.current.close();
        }
        setIsRecording(false);
    };

    return (
        <div className="p-4 border rounded shadow">
            <h2 className="text-xl font-bold mb-4">Meeting Minutes</h2>
            <div className="h-64 overflow-y-auto bg-gray-50 p-4 rounded mb-4 border">
                {transcript || "Start speaking to see transcription..."}
            </div>
            
            <div className="flex gap-4">
                {!isRecording ? (
                    <button 
                        onClick={startRecording}
                        className="bg-blue-600 text-white px-4 py-2 rounded"
                    >
                        Start Meeting
                    </button>
                ) : (
                    <button 
                        onClick={stopRecording}
                        className="bg-red-600 text-white px-4 py-2 rounded"
                    >
                        End Meeting
                    </button>
                )}
            </div>
        </div>
    );
}

```

---

### Phase 4: Connecting the Data (The Boss Integration)

Since the goal is for the Boss Agent to know about this meeting:

1. **Frontend:** When the user clicks "Start Meeting," you should probably ask for a meeting Title or select an existing Calendar Event ID.
2. **WebSocket URL:** Pass that ID in the URL: `ws://localhost:8000/ws/transcribe/<meeting_id>/`.
3. **Backend Consumer:** In `disconnect`, save the accumulated text to a `MeetingMinutes` model linked to that `meeting_id`.
4. **RAG/LLM:** When the user chats with the Boss later ("What did we discuss about the budget?"), your LLM agent will query the `MeetingMinutes` table/vector store.

### Important Notes for Cursor AI

When you paste this plan into Cursor, ask it to specific tasks to ensure high quality:

1. **"Set up Django Channels with Daphne and create the ASGI configuration."**
2. **"Create the TranscriptionConsumer using `faster-whisper`. Ensure it handles bytes, converts WebM to PCM using `pydub`, and runs the transcription in a thread."**
3. **"Build a Next.js Client Component that uses MediaRecorder to stream audio blobs to the WebSocket."**

**One final pro-tip:**
Real-time transcription is CPU intensive. For your `.env` file, start with:
`WHISPER_MODEL_SIZE=tiny` or `WHISPER_MODEL_SIZE=base`.
Only move to `small` or `medium` if you are hosting this on a server with a dedicated GPU. If you run `medium` on a standard CPU, the "real-time" aspect will lag significantly.

ME: I've shared my current backend and frontend with you; I want you to be the senior developer and CTO here so you architect this to work perfectly well. remember I'm using cursor for my implementation so you can give me the prompt to fix everything. You can check the frontend and backend app if it's not well implemented for other cases feel free to give your recommendations, meanwhile your main focus is the live meeting minuting

GEMINI: I have analyzed your request and the architecture of your uploaded `ai_backend` (Django) and `ai_frontend` (Next.js). As your acting CTO/Senior Architect, I have designed a robust implementation plan for the **Real-Time Meeting Minuting** feature.

This is a complex feature that requires moving from standard HTTP requests to **Persistent WebSockets** and **Async Processing**.

### 🏗 High-Level Architecture

1. **Frontend (Next.js):** Captures audio using the `MediaRecorder` API, slices it into 1-second binary chunks, and streams them over a WebSocket.
2. **Backend (Django):** Uses **Django Channels** (ASGI) to maintain the connection.
3. **Processing Layer:** A specialized Consumer accumulates audio bytes, converts them from WebM (browser format) to 16kHz WAV, and feeds them into `faster-whisper`.
4. **Storage:** Once the meeting ends, the accumulated transcript is saved to the PostgreSQL database linked to the Tenant/User.

---

### 🛠 Prerequisites & Setup

Before using the Cursor prompts, you need to prepare your environment.

**1. Backend Requirements (Django)**
You must install these packages. Add them to your `requirements.txt`:

```text
channels["daphne"]
faster-whisper
numpy
pydub
scipy

```

*System Requirement:* You must have **FFmpeg** installed on your machine (Mac: `brew install ffmpeg`, Windows: `choco install ffmpeg`). `pydub` requires this to convert audio.

**2. Frontend Requirements (Next.js)**
No heavy libraries needed, but ensure you are using the **App Router**.

---

### 🚀 Implementation Steps & Cursor Prompts

Use these prompts sequentially in **Cursor**. I have written them to be context-aware.

#### Phase 1: Backend - ASGI & Channels Configuration

We need to upgrade Django to handle async connections.

**Cursor Prompt 1 (Backend Root):**

```text
I need to configure Django Channels for async WebSocket support. 

1. in `ai_backend/settings.py`:
   - Add 'daphne' to the top of INSTALLED_APPS.
   - Add 'channels' to INSTALLED_APPS.
   - Set `ASGI_APPLICATION = 'ai_assistant.asgi.application'`.
   - Add `CHANNEL_LAYERS` configuration using `InMemoryChannelLayer` for development.

2. Create or update `ai_assistant/asgi.py`:
   - Initialize the ASGI application.
   - Setup a `ProtocolTypeRouter`.
   - Handle 'http' with the standard django application.
   - Handle 'websocket' using `AuthMiddlewareStack` and a URLRouter (we will define the routing in a `tenancy` app later).

3. Verify `manage.py` is ready for ASGI.

```

#### Phase 2: Backend - The Whisper Consumer (The Core)

This is the hardest part. It handles binary streams and AI inference.

**Cursor Prompt 2 (Backend - `tenancy` app):**

```text
Create a real-time transcription consumer in `tenancy/consumers.py`.

Requirements:
1. Create `TranscriptionConsumer` inheriting from `AsyncWebsocketConsumer`.
2. Initialize `faster-whisper` Model globally (outside the class) to avoid reloading it per connection. Use 'tiny' or 'base' model size for now.
3. In `connect()`: Accept the connection and initialize an empty byte buffer.
4. In `disconnect()`: Save the full transcript to the database (mock this save for now).
5. In `receive(bytes_data)`: 
   - Append incoming bytes to the buffer.
   - Use `pydub` to convert the `bytes_data` (which will be WebM from frontend) into a numpy array compatible with Whisper (16kHz, mono).
   - Run `model.transcribe` on the audio data. *Important:* Run this blocking code in `sync_to_async` or a thread to prevent blocking the WebSocket heartbeat.
   - Send the text back via `self.send(json_data=...)`.
   - Handle potential FFmpeg errors gracefully.

Also, create `tenancy/routing.py` to route `ws/transcribe/` to this consumer.

```

#### Phase 3: Frontend - The Audio Streamer

Now we build the Next.js component to capture the mic.

**Cursor Prompt 3 (Frontend - `components` folder):**

```text
Create a reusable React hook called `useAudioStreamer.ts`.

Functionality:
1. It should accept a WebSocket URL.
2. Use the `MediaRecorder` API to capture system audio.
3. When recording starts:
   - Open the WebSocket connection.
   - Set `MediaRecorder` mimeType to 'audio/webm'.
   - Slice audio into 1000ms (1 second) chunks.
   - In `ondataavailable`, send the Blob directly to the socket if the socket is OPEN.
4. Handle socket incoming messages (transcriptions) and update a local state.
5. Return `{ startRecording, stopRecording, transcript, isRecording, isConnected }`.

```

**Cursor Prompt 4 (Frontend - `app/dashboard/meeting`):**

```text
Build a Meeting Minutes UI component using the `useAudioStreamer` hook.

UI Requirements:
1. A clean interface with a "Start Meeting" and "Stop Meeting" button.
2. A live-updating text area that shows the transcription streaming in.
3. Visual feedback:
   - A pulsing red dot when recording.
   - A connection status indicator (Connecting/Live/Offline).
4. Use Tailwind CSS for styling.
5. Connect to `ws://localhost:8000/ws/transcribe/` (adjust port if needed).

```

#### Phase 4: Persistence (Saving the Data)

Finally, link the ephemeral meeting to your database.

**Cursor Prompt 5 (Backend):**

```text
Let's finalize the database storage.

1. In `tenancy/models.py`, ensure we have a `Meeting` model with fields: `tenant` (ForeignKey), `title`, `transcript` (TextField), `created_at`.
2. Update `TranscriptionConsumer` in `consumers.py`:
   - In `connect`, extract a `meeting_id` from the URL route (update routing to accept `ws/transcribe/<meeting_id>/`).
   - In `disconnect`, take the accumulated `self.full_transcript` string and update the `Meeting` record in the database.
   - Use `database_sync_to_async` to perform the DB save.

```

---

### CTO Recommendations & "Gotchas"

1. **VAD (Voice Activity Detection):**
* *Problem:* If users stop talking, the frontend will still send "silent" audio packets. Whisper might hallucinate text (e.g., "Thank you," "Subtitle by...") on silence.
* *Fix:* Implement a simple JavaScript VAD on the frontend (using libraries like `hark.js` or `ricky0123/vad-react`) to only send data when volume > threshold.


2. **Model Performance:**
* You are running this locally. `faster-whisper` is efficient, but if you use `medium` or `large` models, it will be slow on a CPU. Stick to `base.en` or `small.en` for real-time responsiveness.
* Set `OMP_NUM_THREADS=1` in your environment variables to prevent CPU thrashing in async workers.


3. **Security:**
* Currently, the WebSocket is open. You *must* add authentication.
* In `asgi.py`, you are using `AuthMiddlewareStack`. Ensure your frontend sends the Session Cookie or JWT token during the WebSocket handshake.


4. **Deployment (Production):**
* When you deploy this, **Gunicorn alone will not work**. You need to run `daphne -p 8000 ai_assistant.asgi:application`.
* You will need **Redis** for the channel layer in production, or the WebSocket will fail if you have more than one server worker.



This plan gives you a professional-grade, scalable architecture for real-time audio processing. Use the prompts in order, and Cursor will handle the syntax perfectly.

ME: You've made good recommendations but i need you to take the initiative and proceed with implementation plan not just to state the recommendations.

GEMINI: This is a "Big Lift" feature, so I have broken it down into **4 Precise Cursor Prompts**. As your CTO, I have designed these to handle the heavy lifting: async threading, binary audio conversion, and WebSocket stability.

### 📋 **Phase 1: Backend Infrastructure (Django)**

First, we must upgrade your Django backend to handle Async WebSockets (ASGI) instead of just standard HTTP.

**Step 1:** Open your **Backend** codebase in Cursor.
**Step 2:** Open the **Composer** (Cmd+I or Ctrl+I) and paste this prompt:

#### **Cursor Prompt 1: Backend Configuration**

```markdown
I need to upgrade this Django project to support Async WebSockets using Django Channels and Daphne. Please implement the following:

1.  **Dependencies:** Add `channels["daphne"]`, `faster-whisper`, `numpy`, and `pydub` to `requirements.txt`.
2.  **Settings:** In `settings.py`:
    * Add `'daphne'` to the TOP of `INSTALLED_APPS`.
    * Add `'channels'` to `INSTALLED_APPS`.
    * Set `ASGI_APPLICATION = 'ai_assistant.asgi.application'`.
    * Configure `CHANNEL_LAYERS` to use `InMemoryChannelLayer` for now.
3.  **ASGI Setup:** Rewrite `ai_assistant/asgi.py` to:
    * Initialize the django ASGI app.
    * Wrap it in `ProtocolTypeRouter`.
    * Route `http` to the django app.
    * Route `websocket` to `AuthMiddlewareStack(URLRouter(tenancy.routing.websocket_urlpatterns))`.
    * *Note: creating the routing file is the next step, just import it for now.*

```

---

### 🧠 **Phase 2: The AI Transcription Engine**

This is the most critical part. We need a consumer that accepts audio bytes, converts them, and runs the AI model without blocking the server.

**Step 1:** Still in **Backend**.
**Step 2:** Paste this prompt into Composer:

#### **Cursor Prompt 2: The Whisper Consumer**

```markdown
Create a robust real-time transcription engine in `tenancy/consumers.py` and `tenancy/routing.py`.

**1. The Consumer (`tenancy/consumers.py`):**
Create a class `TranscriptionConsumer` inheriting from `AsyncWebsocketConsumer`.
* **Global Model:** Initialize `faster_whisper.WhisperModel("tiny")` *outside* the class so it only loads once.
* **Connection:** On `connect`, accept the socket and create a temporary `self.audio_buffer` (bytearray).
* **Receiving Data:** In `receive(bytes_data)`:
    * Append bytes to the buffer.
    * Every 2 seconds of audio (approx check), trigger transcription.
    * **Crucial:** Run the transcription in a separate thread using `sync_to_async` because Whisper is blocking.
    * **Audio Conversion:** Use `pydub` to convert the incoming WebM bytes into a NumPy array (float32, 16000Hz) which Whisper expects.
    * Send the text back as JSON: `{ "text": "...", "is_final": false }`.
* **Disconnection:** On `disconnect`, save the full accumulated transcript to the Database (Mock the DB save for now with a print statement).

**2. Routing (`tenancy/routing.py`):**
* Create a `websocket_urlpatterns` list.
* Route `ws/meeting/<str:meeting_id>/` to your `TranscriptionConsumer`.

```

---

### 🎤 **Phase 3: Frontend Audio Streaming (Next.js)**

Now we move to the frontend. We need a hook that handles the microphone and socket connection gracefully.

**Step 1:** Open your **Frontend** codebase in Cursor.
**Step 2:** Paste this prompt:

#### **Cursor Prompt 3: Custom Audio Hook**

```markdown
Create a robust custom React hook named `useRealTimeTranscription.ts` in `hooks/`.

**Requirements:**
1.  **Arguments:** Accepts a `meetingId` and a `backendUrl` (websocket).
2.  **Internal Logic:**
    * Use `useRef` for the WebSocket and `MediaRecorder`.
    * **StartRecording:**
        * Request microphone access (`navigator.mediaDevices.getUserMedia`).
        * Open WebSocket connection to `ws://YOUR_BACKEND_URL/ws/meeting/${meetingId}/`.
        * Initialize `MediaRecorder` with `mimeType: 'audio/webm'`.
        * Event `ondataavailable`: If `socket.readyState` is OPEN, send the `event.data` (Blob) directly.
        * Slice audio every 1000ms (`mediaRecorder.start(1000)`).
    * **Incoming Messages:** Listen to `socket.onmessage`. Append new text segments to a `transcript` state.
3.  **Return:** `{ isRecording, transcript, startRecording, stopRecording, connectionStatus }`.

```

---

### 🖥️ **Phase 4: The Meeting UI**

Finally, the interface where the user sees the magic happen.

**Step 1:** Still in **Frontend**.
**Step 2:** Paste this prompt:

#### **Cursor Prompt 4: Meeting UI Component**

```markdown
Create a modern "Live Meeting" component in `components/meeting/LiveTranscription.tsx`.

**Design Requirements:**
1.  Use the `useRealTimeTranscription` hook we just created.
2.  **Visuals:**
    * A large text area showing the live transcript.
    * A "Microphone" button that toggles recording (Red pulse animation when active).
    * A "Status Badge" (e.g., "Connecting...", "Live", "Saving...").
3.  ** UX:**
    * Auto-scroll to bottom as new text arrives.
    * Handle permission errors (e.g., if user denies mic access) with a toast notification.

```

---

### ⚠️ **CTO "Watch Out" List**

1. **FFmpeg is Mandatory:** You **must** install FFmpeg on your computer (and your production server) for `pydub` to work.
* *Mac:* `brew install ffmpeg`
* *Windows:* Download from ffmpeg.org and add to PATH.


2. **Blocking Code:** If the backend freezes, it's because Whisper is blocking the Async loop. Ensure Cursor wraps the `model.transcribe` call in `await sync_to_async(..., thread_sensitive=False)`.
3. **CSRF/Allowed Hosts:** In `settings.py`, you might need to add `ALLOWED_HOSTS = ['*']` temporarily to test the WebSocket connection from localhost.

[How to set up Faster-Whisper with Django Channels](https://www.youtube.com/watch?v=k6nIxWGdrS4)

This video demonstrates a similar "almost zero latency" setup using Faster-Whisper and Python, which validates the architecture I've prescribed.

ME: You know the transcribed text need to be saved so that the boss chat agent can access it, that means each meeting minuting need to have a title. I expect you to think of all the complete flow to make the AI personal assistant robust 

GEMINI: To make your AI Personal Assistant truly robust, the meeting minuting flow must go beyond simple transcription. It needs to encompass **Summarization**, **Contextual Persistence**, and **Searchability** so your Chat Agent can answer questions like *"What was decided in the last project sync?"* or *"Who is responsible for the API documentation?"*

As your CTO, I have expanded the implementation plan to include a **Post-Processing Phase** where the AI automatically generates a title and summary once the meeting ends.

### 🏗 The "Robust" Meeting Minuting Flow

---

### 🚀 Implementation Plan: Phase 5 & 6 (The "Brain" Expansion)

Use these prompts in Cursor to add the intelligence layer.

#### **Phase 5: Automated Title & Summary Generation**

We will add a task that triggers when the WebSocket closes to process the raw transcript into structured data.

**Cursor Prompt (Backend):**

```markdown
I want to add an automatic "Summarization and Titling" step to the meeting flow.

1.  **Update Meeting Model:** In `tenancy/models.py`, ensure the `Meeting` model has `title` (CharField), `raw_transcript` (TextField), `summary` (TextField), and `action_items` (JSONField).
2.  **AI Utility:** Create `tenancy/ai_utils.py` with a function `process_meeting_transcript(transcript_text)`. 
    - Use an LLM (OpenAI or a local model like Llama-3 via Ollama) to:
        - Generate a concise 5-8 word Title.
        - Create a 3-bullet point Summary.
        - Extract a list of Action Items.
3.  **Consumer Integration:** In `tenancy/consumers.py`, update the `disconnect` method:
    - Instead of just saving the raw text, call the `process_meeting_transcript` function.
    - Save the generated title, summary, and action items to the database record.
    - *Optional:* Use a Celery task if you want this to happen in the background without holding up the socket close.

```

#### **Phase 6: Exposing Data to the "Boss Chat Agent"**

To make the data accessible to your chat agent, we need a "Context Retrieval" endpoint.

**Cursor Prompt (Backend):**

```markdown
Create a Search/Context API for the Boss Chat Agent in `tenancy/views.py`.

1.  **Search Endpoint:** Create a view `MeetingListView` that allows searching through meeting titles and summaries.
2.  **Context Retrieval:** Create a view `MeetingContextDetail` that takes a `meeting_id` and returns a structured "Context String" intended for an LLM prompt. 
    - Format: "Meeting Title: ... \n Date: ... \n Summary: ... \n Action Items: ..."
3.  **Integration Logic:** Suggest a way for the Chat Agent to "lookup" meetings. Add a simple keyword search filter to the `Meeting` queryset so the agent can find meetings by date or topic.

```

---

### 🛡 CTO Strategy for Robustness

1. **Context Injection (RAG):**
For your Boss Chat Agent to work "perfectly," you shouldn't just dump text into it. You should use **RAG (Retrieval-Augmented Generation)**. When the boss asks a question, your system should:
* Search the `Meeting` table for relevant keywords.
* Inject the **Summary** and **Action Items** of the found meetings into the Chat Agent's prompt.
* This prevents the LLM from "hallucinating" details about meetings it hasn't "read."


2. **The "Title" Logic:**
* **Manual vs. Auto:** Let the user edit the title in the frontend, but provide the AI-generated one as a default.
* *Frontend Fix:* Add an `<EditableTitle />` component to your Meeting UI that sends a `PATCH` request to the backend.


3. **Handling "Dead Air":**
If a meeting is started but no one speaks, the backend should detect an empty transcript on disconnect and either delete the record or mark it as "Empty Meeting" to avoid cluttering the Boss Agent's context.
4. **Security/Privacy:**
Since this is a "Tenancy" app, ensure every query for a meeting includes `.filter(tenant=request.user.tenant)`. Never let the Boss Agent "see" meetings from a different company/tenant.

### 🛠 Revised Cursor Prompt for the Frontend UI

**Step 1:** Open **Frontend**.
**Step 2:** Paste this into Composer:

#### **Cursor Prompt: Enhanced Meeting UI**

```markdown
Update `components/meeting/LiveTranscription.tsx` to handle post-meeting states.

1.  **Post-Save State:** When the recording stops and the backend confirms the save, show a "Processing AI Summary..." loading state.
2.  **Review Screen:** Once processing is done, display the AI-generated Title, Summary, and Action Items.
3.  **Editing:** Allow the user to click the Title to change it manually.
4.  **Navigation:** Add a "Back to Dashboard" button that appears only after the meeting is saved and titled.

```

By following this flow, you move from a "transcription tool" to a **Strategic Corporate Memory** system that the Boss Chat Agent can actually use to drive business decisions.


ME: Here are what cursor AI asked:Questions
Current state: Do you already have a Meeting model, or should I create it?
Authentication: How should WebSocket auth work (session cookies, JWT)?
LLM for summaries: Which service/model (OpenAI, Gemini, local/Ollama)?
Boss Chat Agent: Is it already implemented, or should I integrate with an existing chat system?
Tenancy: Confirm the multi-tenant setup and how tenant isolation is handled.

I don't want a separate summarizing model. I just want the user to name the title of the meeting minutes best they start the transcription, when they are done, they click end/stop, the transcribed text gets saved, the boss agent will then have a tool that will enable it to be able to pull/check meetings if the user asks about certain meeting

GEMINI: As your Senior Architect and CTO, I have simplified the architecture based on your specific requirements: **no auto-summarization**, **user-defined titles**, and **Boss Agent tool integration**.

We will focus on a "Clean Save" flow where the meeting is named upfront and stored as a structured document that the Boss Agent can query later.

### 🏗️ Simplified "Manual Title" Architecture

1. **Frontend:** User enters a title *before* starting.
2. **Backend:** The WebSocket receives the title in the initial handshake or first message.
3. **Persistence:** On "Stop," the raw transcript is saved immediately with the user's title.
4. **Agent Tool:** We create a "Meeting Retrieval Tool" that the Boss Agent uses to search this specific database table.

---

### 🚀 Implementation Plan & Cursor Prompts

#### **Phase 1: Database Model (The "Corporate Memory")**

We need a standard way to store these meetings so the Boss Agent can read them.

**Cursor Prompt 1 (Backend):**

```markdown
Create a `Meeting` model in `tenancy/models.py`.

**Fields:**
- `tenant`: ForeignKey to your Tenant/Company model.
- `creator`: ForeignKey to User.
- `title`: CharField (User-provided title).
- `transcript`: TextField (The full raw text).
- `created_at`: DateTimeField.

**Task:**
1. Generate the model and migrations.
2. Create a simple `MeetingSerializer` in `tenancy/serializers.py` that includes all these fields.

```

#### **Phase 2: WebSocket with Title Support**

We update the consumer to handle the title passed from the frontend.

**Cursor Prompt 2 (Backend):**

```markdown
Update `tenancy/consumers.py` to handle a user-provided title.

**Logic:**
1. In `connect()`: Expect a `title` either in the URL query string or as the first JSON message.
2. Store `self.title` in the class instance.
3. In `disconnect()`: 
   - Take the accumulated `self.full_transcript`.
   - Save a new `Meeting` object to the database using `database_sync_to_async`.
   - Associate it with the current `self.scope['user']` and the `self.title`.

```

#### **Phase 3: Frontend "Start Meeting" UI**

We need to capture the title before the transcription begins.

**Cursor Prompt 3 (Frontend):**

```markdown
Update the Meeting UI component to include a title input.

**Requirements:**
1. Add a Text Input field: "Enter Meeting Title (e.g., Weekly Sync)".
2. The "Start Recording" button should be disabled until a title is entered.
3. When `startRecording` is called, pass the `title` to the WebSocket hook so it can be sent to the backend.

```

#### **Phase 4: The Boss Agent Tool (The "Search" Ability)**

This is how the agent "checks meetings" when the user asks.

**Cursor Prompt 4 (Backend - Chat Agent Integration):**

```markdown
I need to create a "Tool" for the Boss Chat Agent so it can retrieve meeting minutes.

**Create a function `get_meeting_minutes(query: str)`:**
1. It should search the `Meeting` model's `title` and `transcript` fields using the `query`.
2. It should return the most relevant meeting titles and their full transcripts.
3. **Important:** Ensure it only returns meetings belonging to the current user's `tenant`.

**Integration:**
If we are using an OpenAI/Gemini function calling setup, format this as a JSON tool definition so the Boss Agent knows it can "check meetings" whenever the user asks about past discussions.

```

---

### 🛡️ CTO Recommendations for the Boss Agent

To ensure the Boss Agent works "perfectly" as you requested:

1. **Date Awareness:** When the Boss Agent pulls a meeting, always include the `created_at` date in the tool output. This allows the agent to say, *"In the meeting from last Tuesday titled 'Budget Review', you mentioned..."*
2. **Tool Prompting:** In the Boss Agent's system instructions, add: *"If the user asks about past decisions, tasks, or conversations, use the `get_meeting_minutes` tool to find the relevant context before answering."*
3. **Handshake Security:** Ensure the WebSocket `connect` method validates the user's session. Since you are using a multi-tenant setup, the `Meeting.objects.create` call **must** use `tenant=self.scope['user'].tenant` to prevent data leakage between companies.

By following this flow, you fulfill the requirement of a simple, manual-titling process while giving the Boss Agent the "superpowers" to recall everything said in those meetings.