# Jewel AI — Lifestyle Video Pipeline

An end-to-end AI pipeline that turns a jewellery product photo and a creative brief into a polished lifestyle video ad. It generates scene narratives, photorealistic campaign images, and motion video clips — all from a single web interface.

---

## How It Works — Full Workflow

```
Product photo + Brief
        ↓
  Gemini analyzes jewellery (metal, stones, cut, setting)
        ↓
  Gemini writes scene narrative (N shots from 1 scenario)
        ↓
  Gemini generates scene images (product-anchored)
        ↓
  Veo 2 (Google) or Kling o3 (fal.ai) animates each image into a video clip
        ↓
  ffmpeg stitches clips into final MP4
```

---

### Step 1 — Brief

| Field | Purpose |
|---|---|
| **Product image** | Upload a photo of the jewellery piece. Gemini immediately analyzes it — identifying metal color and finish, stone type and cut, setting style, silhouette, and distinguishing features. This spec anchors every image generated later. |
| **Concept / narrative** | What scenario do you want? One sentence or a full scene-by-scene breakdown. |
| **Brand style / tone** | e.g. *Rich, classic, legacy-driven* or *Light, playful, modern*. Flows into every image and video clip. |
| **Mood board** | Text description of the visual mood — e.g. *Soft light, flowers, pastel tones, natural linen*. Same flow as brand style. |
| **Number of scenes** | 2–6. Hidden when you've written your own scenes. |
| **Jewellery only — no model** | Toggle for product-only shots (jewellery in its environment, no person). Default is lifestyle with a model. |
| **Narrative mode** | Two modes — *Generate scenes for me* (AI writes the shots) or *My brief already has scenes* (AI faithfully extracts your scene-by-scene breakdown into structured format without rewriting anything). |

**On clicking Generate scenes →**

1. The session is created. If a product image is uploaded, it is analyzed synchronously — jewellery type, display name, description, and a goldsmith-grade visual spec are written into the session before the narrative call begins.
2. `generate-narrative` is called. Gemini receives the brief, jewellery details, and brand/mood direction, and either:
   - **Generates** a shot progression (wide → medium → macro → fresh angle) within the single scenario you described, or
   - **Parses** your pre-written scenes faithfully into structured JSON without interpretation.
3. You land on the Scenes step with a full narrative: video title, overall mood, global style, and one card per scene.

---

### Step 2 — Scenes

Each scene card shows title, setting, lighting, camera angle, description (editable inline), and jewellery placement notes. Edit scene descriptions before generating images. Click **Generate images →** when ready.

---

### Step 3 — Images

For each scene, Gemini's image model (`gemini-2.5-flash-image`) generates a photorealistic campaign photograph.

**The image prompt is structured in priority order:**

1. **Product match spec** — the goldsmith-grade breakdown extracted from your product photo. The reference product image is also attached so the model has both a text spec and a visual anchor.
2. **Scene directions** — title, visual description, setting, lighting, camera angle, mood, jewellery placement.
3. **Brand direction** — global style from the narrative + brand style/tone + mood board text.
4. **Rendering requirements** — tack sharp on jewellery, luxury brand aesthetic, 16:9, no text.

Image generation retries automatically up to 3 times with backoff on transient API errors.

**Per scene you can:**
- **Approve** the image to include it in the final video
- **Regenerate** with optional feedback ("more light on the gem", "wider shot")
- **Download** the image directly
- **Set clip duration** — range depends on the selected video backend (see below)
- **Select video backend** — choose Veo 2 or Kling here; the clip duration slider adjusts automatically

**Video backend selection (in this step):**

| Backend | Clip duration | Prompt limit | Requires |
|---|---|---|---|
| **Veo 2** · Google (default) | 5–8 s | 4096 chars | `GEMINI_API_KEY` |
| **Kling o3** · fal.ai | 3–15 s | 2500 chars | `FAL_KEY` |

Switching backend resets all clip durations to that backend's minimum (5 s for Veo 2, 3 s for Kling). The selection is persisted to the session.

All image generation calls run in parallel. A distributed PostgreSQL advisory lock prevents race conditions when parallel image calls write back to the same session simultaneously.

---

### Step 4 — Complete

The approved scenes appear in a filmstrip. **Generate video** kicks off the video pipeline:

1. The job is written to the `video_jobs` table with `status: pending`.
2. The **worker process** claims the job atomically (`FOR UPDATE SKIP LOCKED`) and begins processing.
3. Each approved scene's image is fetched from R2 object storage and sent to the selected video backend:
   - **Veo 2**: image bytes + prompt sent directly to `veo-2.0-generate-001`. Generation is async — the worker polls every 15 s until done (up to 10 min timeout per clip).
   - **Kling o3**: image is uploaded to fal.ai CDN, then `fal-ai/kling-video/o3/standard/image-to-video` is called synchronously.
4. Clips are generated in parallel (up to 4 at once) and saved to R2.
5. Progress is shown live with a polling bar — clips done / total.
6. ffmpeg downloads all clips from R2 to a temporary directory, stitches them into `final_video.mp4` using a filter graph that trims each clip to its exact target duration, then uploads the result back to R2.
7. The video player appears. You can watch in the browser, download the full video, or download individual scene clips.

---

## Architecture

```
aivideos/
├── backend/
│   ├── main.py              # FastAPI app — all API routes
│   ├── gemini_service.py    # Gemini API calls (analysis, narrative, image gen)
│   ├── veo_service.py       # Veo 2 video generation (image-to-video, async polling)
│   ├── fal_service.py       # fal.ai / Kling video generation
│   ├── video_jobs.py        # Video job execution logic (called by worker)
│   ├── worker.py            # Job queue worker — polls Postgres, processes jobs
│   ├── pipeline_service.py  # PostgreSQL session/job CRUD, R2 file storage, ffmpeg
│   ├── prompts.py           # All Gemini prompt strings
│   └── model/               # Optional: place model.png here (unused, reserved)
├── frontend/
│   ├── index.html           # AngularJS 1.8 SPA — 4-step flow
│   ├── js/app.js            # ApiService + PipelineCtrl
│   └── css/main.css         # Dark luxury theme with light mode toggle
├── docker-compose.yml       # PostgreSQL (local dev)
├── .env                     # API keys (see setup below)
└── .env.example
```

### Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.11+, FastAPI, uvicorn |
| AI — text | Google Gemini (`gemini-2.5-flash-lite`) |
| AI — images | Google Gemini (`gemini-2.5-flash-image`) |
| AI — video (default) | Veo 2 via Google AI (`veo-2.0-generate-001`) |
| AI — video (alternative) | Kling o3 via fal.ai (`fal-ai/kling-video/o3/standard/image-to-video`) |
| Video assembly | ffmpeg |
| Frontend | AngularJS 1.8, served as static files from FastAPI |
| Session / job storage | PostgreSQL (JSONB) |
| File storage | Cloudflare R2 (S3-compatible) |

### Stateless design

The web tier is fully stateless — any number of FastAPI instances can run behind a load balancer. All persistent state lives in shared external services:

| Data | Store |
|---|---|
| Session data (brief, scenes, status, metadata) | PostgreSQL — `sessions` table |
| Video job progress and state | PostgreSQL — `video_jobs` table |
| Distributed session locks | PostgreSQL advisory locks |
| Uploaded product images | Cloudflare R2 |
| Generated scene images | Cloudflare R2 |
| Video clips + final video | Cloudflare R2 |

Images and videos are served via **presigned R2 URLs** (1-hour expiry) — the app server is not in the data path for file delivery.

**Worker:** Multiple worker processes can run in parallel safely. Job claiming uses `FOR UPDATE SKIP LOCKED` so each job is processed by exactly one worker. If a worker crashes mid-job, the job remains `running` until manually reset (heartbeat/watchdog not yet implemented).

### API routes

```
POST  /api/sessions                                   Create session (multipart form)
POST  /api/sessions/{id}/generate-narrative           Generate or parse scene narrative
GET   /api/sessions/{id}                              Get session state
POST  /api/sessions/{id}/scenes/{sid}/generate-image  Generate scene image
POST  /api/sessions/{id}/scenes/{sid}/regenerate      Regenerate with optional feedback note
PATCH /api/sessions/{id}/scenes/{sid}                 Approve / edit description / set clip duration
PATCH /api/sessions/{id}/video-backend                Set video backend (veo | fal) for the session
POST  /api/sessions/{id}/generate-video               Enqueue video job → returns job_id
GET   /api/sessions/{id}/video-job/{job_id}           Poll job status
GET   /api/sessions/{id}/images/{filename}            Redirect to R2 presigned URL (?download=true)
GET   /api/sessions/{id}/video/{filename}             Redirect to R2 presigned URL (?download=true)
POST  /api/analyze-product                            Instant jewellery analysis (no session needed)
GET   /api/config                                     Runtime config (image backend)
```

### Concurrency model

- **Image generation** — FastAPI runs sync endpoints in a thread pool. A per-session PostgreSQL advisory lock prevents race conditions when parallel image calls write back to the same session simultaneously.
- **Video generation** — Jobs are written to Postgres as `pending` and picked up by the worker process. Within a job, a `ThreadPoolExecutor` (max 4 workers) generates all clips in parallel. Progress is written back to Postgres, polled every 2 seconds by the frontend.

---

## Setup

### Prerequisites

- Python 3.11+
- Docker (for PostgreSQL)
- ffmpeg installed and on PATH (`ffmpeg -version` should work)
- A Google Gemini API key (required — used for text, images, and Veo 2 video)
- A fal.ai API key (optional — only needed if using Kling for video generation)
- A Cloudflare R2 bucket with API credentials

### Install

```bash
cd aivideos
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

### Configure

Copy `.env.example` to `.env` and fill in your values:

```env
GEMINI_API_KEY=your_gemini_api_key_here
FAL_KEY=your_fal_api_key_here          # optional — only for Kling

# Cloudflare R2
R2_ACCOUNT_ID=your_cloudflare_account_id
R2_ACCESS_KEY_ID=your_r2_access_key_id
R2_SECRET_ACCESS_KEY=your_r2_secret_access_key
R2_BUCKET_NAME=your_bucket_name

# PostgreSQL (matches docker-compose defaults)
DATABASE_URL=postgresql://aivideos:aivideos@127.0.0.1:5432/aivideos
```

### Run

**1. Start PostgreSQL:**
```bash
docker compose up -d
```

**2. Start the API server:**
```bash
cd backend
uvicorn main:app --reload
```

**3. Start the video worker** (separate terminal):
```bash
cd backend
python worker.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The database tables (`sessions`, `video_jobs`) are created automatically on first startup.

---

## Key design decisions

**Stateless web tier** — all session, job, and file state is externalized to PostgreSQL and Cloudflare R2. The FastAPI app holds no in-process state between requests. Multiple instances can be deployed behind a load balancer without sticky sessions.

**PostgreSQL as job queue** — video jobs are persisted as JSONB rows in `video_jobs`. Workers claim jobs atomically with `SELECT FOR UPDATE SKIP LOCKED`, allowing multiple workers to run in parallel without coordination overhead or an additional queue service.

**Single-scenario discipline** — the narrative prompt instructs Gemini to behave like a cinematographer breaking down one location shoot into multiple shots (wide → medium → macro → fresh angle), not a writer inventing different settings for each scene. This keeps all scenes visually coherent.

**Product-first image prompting** — the image generation prompt opens with the product match spec as the `#1 CONSTRAINT`, before any scene directions. The reference product image is attached alongside the text spec for dual-modality anchoring.

**Two narrative modes** — the "My brief already has scenes" mode sends a faithful extraction prompt instead of a creative generation prompt, so detailed user-written scene breakdowns are honored exactly rather than reinterpreted.

**Synchronous product analysis on session creation** — when a product image is uploaded, Gemini analyzes it synchronously before the session is returned. This ensures jewellery type, visual spec, and description are always available for narrative generation without a separate round-trip.

**Dual video backend with per-session selection** — Veo 2 and Kling have different strengths (Veo 2: higher quality, 5–8 s clips; Kling: faster, 3–15 s clips). The backend is selected in the Images step so clip durations can be adjusted before video generation. Switching backend resets all clip durations to the new backend's minimum.

**Brand and mood inheritance** — brand style/tone and mood board text flow into all three generation stages: narrative (sets creative direction), image (included as a clearly labelled `BRAND DIRECTION` block), and video clip prompts (appended as style suffixes).

**Clip duration precision** — each scene's clip duration is set independently. ffmpeg's `trim=end=N,setpts=PTS-STARTPTS` filter trims each clip to its exact target duration before concatenation.

**Image generation resilience** — the Gemini image model (`gemini-2.5-flash-image`) is in preview and can return transient errors. All image generation calls retry up to 3 times with 2s / 5s / 10s backoff. The `finish_reason` on blocked candidates is logged to distinguish safety filter blocks from API errors.

**R2 presigned URLs for media delivery** — images and videos are never proxied through the app server. The serve endpoints generate a presigned R2 URL and return a 302 redirect. The browser fetches files directly from R2, keeping the app server out of the data path.
