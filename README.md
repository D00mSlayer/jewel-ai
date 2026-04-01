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
  Kling o3 (via fal.ai) animates each image into a video clip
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
- **Set clip duration** (3–15 seconds) per scene

All image generation calls run in parallel. A per-session threading lock prevents race conditions when multiple scenes write back to the same session file simultaneously.

---

### Step 4 — Complete

The approved scenes appear in a filmstrip. **Generate video** kicks off the video pipeline:

1. Each approved scene's image is uploaded to fal.ai's CDN.
2. Kling o3 (`fal-ai/kling-video/o3/standard/image-to-video`) animates each image into a motion clip. Clips are generated in parallel (up to 4 at once). Audio generation is disabled.
3. Progress is shown live with a polling bar — clips done / total.
4. ffmpeg stitches all clips into a single `final_video.mp4`, trimming each clip to its exact target duration using a filter graph before concatenation.
5. The video player appears. You can watch in the browser, download the full video, or download individual scene clips.

---

## Architecture

```
aivideos/
├── backend/
│   ├── main.py              # FastAPI app — all API routes and video job system
│   ├── gemini_service.py    # All Gemini API calls (analysis, narrative, image gen)
│   ├── prompts.py           # All Gemini prompt strings
│   ├── fal_service.py       # fal.ai integration (image upload, Kling video gen)
│   ├── pipeline_service.py  # Session persistence, file storage, ffmpeg stitching
│   ├── model/               # Optional: place model.png here for cross-scene consistency
│   └── storage/             # Generated sessions, images, and videos (gitignored)
├── frontend/
│   ├── index.html           # AngularJS 1.8 SPA — 4-step flow
│   ├── js/app.js            # ApiService + PipelineCtrl
│   └── css/main.css         # Dark luxury theme with light mode toggle
├── .env                     # API keys (see setup below)
└── .env.example
```

### Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.11+, FastAPI, uvicorn |
| AI — text | Google Gemini (`gemini-2.5-flash-lite`) |
| AI — images | Google Gemini (`gemini-2.5-flash-image`) |
| AI — video | Kling o3 via fal.ai (`fal-ai/kling-video/o3/standard/image-to-video`) |
| Video assembly | ffmpeg |
| Frontend | AngularJS 1.8, served as static files from FastAPI |
| Session storage | Local JSON files + image/video files under `backend/storage/` |

### API routes

```
POST /api/sessions                                    Create session (multipart form)
POST /api/sessions/{id}/generate-narrative            Generate or parse scene narrative
POST /api/sessions/{id}/scenes/{sid}/generate-image   Generate scene image
POST /api/sessions/{id}/scenes/{sid}/regenerate       Regenerate with optional feedback note
PATCH /api/sessions/{id}/scenes/{sid}                 Approve / edit description / set clip duration
POST /api/sessions/{id}/generate-video                Start async video job → returns job_id
GET  /api/sessions/{id}/video-job/{job_id}            Poll job status
GET  /api/sessions/{id}/images/{filename}             Serve generated image (?download=true)
GET  /api/sessions/{id}/video/{filename}              Serve video clip or final video (?download=true)
POST /api/analyze-product                             Instant jewellery analysis (no session needed)
GET  /api/config                                      Runtime config (model loaded, fal available)
```

### Concurrency model

- **Image generation** — FastAPI runs sync endpoints in a thread pool. A per-session `threading.Lock` prevents race conditions when parallel image calls write back to the same session JSON.
- **Video generation** — A background `threading.Thread` runs the job. A `ThreadPoolExecutor` (max 4 workers) generates all clips in parallel. An in-memory job dict tracks progress, polled every 2 seconds by the frontend.

---

## Setup

### Prerequisites

- Python 3.11+
- ffmpeg installed and on PATH (`ffmpeg -version` should work)
- A Google Gemini API key
- A fal.ai API key (optional — only needed for video generation)

### Install

```bash
cd aivideos
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

### Configure

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_gemini_api_key_here
FAL_KEY=your_fal_api_key_here
STORAGE_DIR=/path/to/storage/directory
```

### Optional: model reference image

For consistent cross-scene model appearance, place a portrait photo at `backend/model/model.png` (or `.jpg` / `.webp`). At startup the app analyzes the portrait and uses it as a visual identity anchor for all lifestyle scenes. Remove the file to use a generic model description instead.

### Run

```bash
cd backend
uvicorn main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

---

## Key design decisions

**Single-scenario discipline** — the narrative prompt instructs Gemini to behave like a cinematographer breaking down one location shoot into multiple shots (wide → medium → macro → fresh angle), not a writer inventing different settings for each scene. This keeps all scenes visually coherent.

**Product-first image prompting** — the image generation prompt opens with the product match spec as the `#1 CONSTRAINT`, before any scene directions. The reference product image is attached alongside the text spec for dual-modality anchoring.

**Two narrative modes** — the "My brief already has scenes" mode sends a faithful extraction prompt instead of a creative generation prompt, so detailed user-written scene breakdowns are honored exactly rather than reinterpreted.

**Synchronous product analysis on session creation** — when a product image is uploaded, Gemini analyzes it synchronously before the session is returned. This ensures jewellery type, visual spec, and description are always available for narrative generation without a separate round-trip. The `/api/analyze-product` endpoint still exists for instant UI-side preview.

**Brand and mood inheritance** — brand style/tone and mood board text flow into all three generation stages: narrative (sets creative direction), image (included as a clearly labelled `BRAND DIRECTION` block), and video clip prompts (appended as style suffixes).

**Clip duration precision** — Kling o3 supports integer durations from 3–15 seconds natively. Each scene's clip duration is set independently in the Images step. ffmpeg's `trim=end=N,setpts=PTS-STARTPTS` filter trims each clip to its exact target duration before concatenation.

**Image generation resilience** — the Gemini image model (`gemini-2.5-flash-image`) is in preview and can return transient 500 errors. All image generation calls retry up to 3 times with 2s / 5s / 10s backoff. The `finish_reason` on blocked candidates is logged to distinguish safety filter blocks from API errors.
