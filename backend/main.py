import logging
import os
import uuid as _uuid
from typing import Optional

from dotenv import load_dotenv

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import fal_service as fal
import gemini_service as gemini
import pipeline_service as pipeline
import veo_service as veo

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

app = FastAPI(title="AI Jewellery Video Pipeline", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class SceneUpdate(BaseModel):
    description: Optional[str] = None
    approved: Optional[bool] = None
    clip_duration: Optional[int] = None


class VideoBackendRequest(BaseModel):
    video_backend: str  # "fal" or "veo"


class RegenerateRequest(BaseModel):
    note: Optional[str] = None


def _run_image_generation(
    session: dict,
    scene: dict,
    note: Optional[str] = None,
) -> tuple[bytes, str, str]:
    product_desc = session.get("product_description")
    jewellery_only = session.get("jewellery_only", False)
    product_bytes = None
    product_mime = None
    if session.get("product_image_filename"):
        product_bytes = pipeline.get_upload_bytes(
            session["session_id"],
            session["product_image_filename"],
        )
        product_mime = session["product_image_mime"]

    return gemini.generate_scene_image(
        scene=scene,
        product_description=product_desc,
        product_match_spec=session.get("product_match_spec"),
        product_image_bytes=product_bytes,
        product_mime_type=product_mime,
        regeneration_note=note,
        jewellery_only=jewellery_only,
        jewellery_type=session.get("jewellery_type"),
        brand_style=session.get("brand_style"),
        mood_board=session.get("mood_board"),
        global_style=session.get("global_style"),
    )


def _save_and_update_scene(
    session: dict,
    scene: dict,
    img_bytes: bytes,
    mime_type: str,
    prompt: str,
) -> str:
    scene["generation_count"] = scene.get("generation_count", 0) + 1
    filename = pipeline.save_scene_image(
        session["session_id"],
        scene["id"],
        scene["generation_count"],
        img_bytes,
        mime_type,
    )
    scene["image_filename"] = filename
    scene["image_prompt"] = prompt
    scene["approved"] = False
    return filename


@app.post("/api/analyze-product")
async def analyze_product(product_image: UploadFile = File(...)):
    data = await product_image.read()
    mime = product_image.content_type or "image/jpeg"
    try:
        return gemini.analyze_product_image(data, mime)
    except Exception as e:
        raise HTTPException(502, f"Analysis failed: {e}")


@app.get("/api/config")
def get_config():
    return {"image_backend": "gemini"}


@app.post("/api/sessions")
async def create_session(
    brief: str = Form(...),
    num_scenes: int = Form(4),
    brand_style: Optional[str] = Form(None),
    mood_board: Optional[str] = Form(None),
    jewellery_only: bool = Form(False),
    parse_scenes: bool = Form(False),
    product_image: Optional[UploadFile] = File(None),
    jewellery_type: Optional[str] = Form(None),
    jewellery_type_display: Optional[str] = Form(None),
    jewellery_description: Optional[str] = Form(None),
    jewellery_match_spec: Optional[str] = Form(None),
):
    session = pipeline.create_session(
        brief=brief,
        num_scenes=num_scenes,
        brand_style=brand_style,
    )
    session["jewellery_only"] = jewellery_only
    session["parse_scenes"] = parse_scenes
    if mood_board:
        session["mood_board"] = mood_board
    sid = session["session_id"]

    if product_image and product_image.filename:
        ext = product_image.filename.rsplit(".", 1)[-1].lower()
        filename = f"product.{ext}"
        data = await product_image.read()
        pipeline.save_upload(sid, filename, data)
        session["product_image_filename"] = filename
        session["product_image_mime"] = product_image.content_type or f"image/{ext}"
        if fal.is_available():
            try:
                session["product_fal_url"] = fal.upload_image(
                    data,
                    session["product_image_mime"],
                )
                log.info("Product image uploaded to fal CDN")
            except Exception as e:
                log.warning("Could not upload product image to fal CDN: %s", e)
        if not jewellery_type:
            try:
                analysis = gemini.analyze_product_image(
                    data,
                    session["product_image_mime"],
                )
                session["jewellery_type"] = analysis.get("type")
                session["jewellery_type_display"] = analysis.get("display_name")
                session["product_description"] = analysis.get("description")
                session["product_match_spec"] = analysis.get("match_spec")
            except Exception as e:
                log.warning("Product image analysis failed: %s", e)

    if jewellery_type:
        session["jewellery_type"] = jewellery_type
    if jewellery_type_display:
        session["jewellery_type_display"] = jewellery_type_display
    if jewellery_description:
        session["product_description"] = jewellery_description
    if jewellery_match_spec:
        session["product_match_spec"] = jewellery_match_spec

    pipeline.save_session(session)
    return session


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    session = pipeline.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    return session


@app.post("/api/sessions/{session_id}/generate-narrative")
def generate_narrative(session_id: str):
    session = pipeline.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")

    product_desc = session.get("product_description")

    try:
        narrative = gemini.generate_narrative(
            brief=session["brief"],
            num_scenes=session["num_scenes"],
            product_description=product_desc,
            jewellery_type=session.get("jewellery_type"),
            jewellery_type_display=session.get("jewellery_type_display"),
            brand_style=session.get("brand_style"),
            mood_board=session.get("mood_board"),
            jewellery_only=session.get("jewellery_only", False),
            parse_scenes=session.get("parse_scenes", False),
        )
    except Exception as e:
        raise HTTPException(502, f"Narrative generation failed: {e}")

    session["video_title"] = narrative.get("video_title")
    session["overall_mood"] = narrative.get("overall_mood")
    session["global_style"] = narrative.get("global_style")
    session["scenes"] = narrative.get("scenes", [])
    for scene in session["scenes"]:
        scene.setdefault("image_filename", None)
        scene.setdefault("image_prompt", None)
        scene.setdefault("approved", False)
        scene.setdefault("generation_count", 0)
        scene.setdefault("clip_duration", 5)

    session["status"] = "narrative_generated"
    pipeline.save_session(session)
    return session


@app.post("/api/sessions/{session_id}/scenes/{scene_id}/generate-image")
def generate_image(session_id: str, scene_id: str):
    with pipeline.session_lock(session_id):
        session = pipeline.get_session(session_id)
        if not session:
            raise HTTPException(404, "Session not found")
        scene = next((s for s in session["scenes"] if s["id"] == scene_id), None)
        if not scene:
            raise HTTPException(404, "Scene not found")
        scene_snapshot = dict(scene)

    try:
        img_bytes, mime_type, prompt = _run_image_generation(session, scene_snapshot)
    except Exception as e:
        log.error("Scene %s image generation failed: %s", scene_id, e)
        raise HTTPException(502, f"Image generation failed: {e}")

    with pipeline.session_lock(session_id):
        session = pipeline.get_session(session_id)
        scene = next((s for s in session["scenes"] if s["id"] == scene_id), None)
        filename = _save_and_update_scene(session, scene, img_bytes, mime_type, prompt)
        session["status"] = "images_in_progress"
        pipeline.save_session(session)

    return {"scene_id": scene_id, "image_filename": filename, "scene": scene}


@app.post("/api/sessions/{session_id}/scenes/{scene_id}/regenerate")
def regenerate_image(session_id: str, scene_id: str, body: RegenerateRequest = None):
    with pipeline.session_lock(session_id):
        session = pipeline.get_session(session_id)
        if not session:
            raise HTTPException(404, "Session not found")
        scene = next((s for s in session["scenes"] if s["id"] == scene_id), None)
        if not scene:
            raise HTTPException(404, "Scene not found")
        scene_snapshot = dict(scene)

    try:
        img_bytes, mime_type, prompt = _run_image_generation(
            session,
            scene_snapshot,
            note=body.note if body else None,
        )
    except Exception as e:
        log.error("Scene %s regeneration failed: %s", scene_id, e)
        raise HTTPException(502, f"Image regeneration failed: {e}")

    with pipeline.session_lock(session_id):
        session = pipeline.get_session(session_id)
        scene = next((s for s in session["scenes"] if s["id"] == scene_id), None)
        filename = _save_and_update_scene(session, scene, img_bytes, mime_type, prompt)
        pipeline.save_session(session)

    return {"scene_id": scene_id, "image_filename": filename, "scene": scene}


@app.patch("/api/sessions/{session_id}/scenes/{scene_id}")
def update_scene(session_id: str, scene_id: str, update: SceneUpdate):
    with pipeline.session_lock(session_id):
        session = pipeline.get_session(session_id)
        if not session:
            raise HTTPException(404, "Session not found")
        scene = next((s for s in session["scenes"] if s["id"] == scene_id), None)
        if not scene:
            raise HTTPException(404, "Scene not found")

        if update.description is not None:
            scene["description"] = update.description
        if update.approved is not None:
            scene["approved"] = update.approved
        if update.clip_duration is not None:
            backend = session.get("video_backend", "fal")
            dur_min = (
                veo.CLIP_DURATION_MIN if backend == "veo" else fal.CLIP_DURATION_MIN
            )
            dur_max = (
                veo.CLIP_DURATION_MAX if backend == "veo" else fal.CLIP_DURATION_MAX
            )
            scene["clip_duration"] = max(dur_min, min(dur_max, update.clip_duration))

        scenes_with_images = [s for s in session["scenes"] if s.get("image_filename")]
        if scenes_with_images and all(s["approved"] for s in scenes_with_images):
            session["status"] = "complete"

        pipeline.save_session(session)
    return scene


@app.patch("/api/sessions/{session_id}/video-backend")
def set_video_backend(session_id: str, body: VideoBackendRequest):
    if body.video_backend not in ("fal", "veo"):
        raise HTTPException(400, "video_backend must be 'fal' or 'veo'")
    with pipeline.session_lock(session_id):
        session = pipeline.get_session(session_id)
        if not session:
            raise HTTPException(404, "Session not found")
        session["video_backend"] = body.video_backend
        # Clamp existing clip durations to the new backend's range
        dur_min = (
            veo.CLIP_DURATION_MIN
            if body.video_backend == "veo"
            else fal.CLIP_DURATION_MIN
        )
        dur_max = (
            veo.CLIP_DURATION_MAX
            if body.video_backend == "veo"
            else fal.CLIP_DURATION_MAX
        )
        for scene in session["scenes"]:
            if scene.get("clip_duration") is not None:
                scene["clip_duration"] = max(
                    dur_min,
                    min(dur_max, scene["clip_duration"]),
                )
        pipeline.save_session(session)
    return {"video_backend": body.video_backend}


@app.get("/api/sessions/{session_id}/images/{filename}")
def serve_image(session_id: str, filename: str, download: bool = False):
    url = pipeline.get_image_presigned_url(session_id, filename, download=download)
    return RedirectResponse(url)

@app.post("/api/sessions/{session_id}/generate-video")
def generate_video(session_id: str):
    session = pipeline.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")

    video_backend = session.get("video_backend", "fal")
    if video_backend == "veo":
        if not veo.is_available():
            raise HTTPException(400, "GEMINI_API_KEY is required for Veo generation.")
    else:
        if not fal.is_available():
            raise HTTPException(400, "FAL_KEY is required for Kling/fal.ai generation.")

    approved = [
        s for s in session["scenes"] if s.get("approved") and s.get("image_filename")
    ]
    skipped = [
        s["id"]
        for s in session["scenes"]
        if s.get("approved") and not s.get("image_filename")
    ]
    if skipped:
        log.warning("Skipping (no image): %s", skipped)
    if not approved:
        raise HTTPException(
            400,
            "No approved scenes with images. Generate images first, then approve them.",
        )

    backend_label = "Veo 2" if video_backend == "veo" else "Kling"
    job_id = str(_uuid.uuid4())
    pipeline.job_create(
        job_id,
        {
            "job_id": job_id,
            "session_id": session_id,
            "status": "pending",
            "done": 0,
            "total": len(approved),
            "message": f"Queued — {len(approved)} clips via {backend_label}…",
            "final_video_filename": None,
            "skipped_scenes": skipped,
            "video_backend": video_backend,
        },
    )
    log.info("Queued job %s (%s, %d scenes)", job_id, backend_label, len(approved))

    return {"job_id": job_id, "total": len(approved), "skipped_scenes": skipped}


@app.get("/api/sessions/{session_id}/video-job/{job_id}")
def video_job_status(session_id: str, job_id: str):
    job = pipeline.job_get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@app.get("/api/sessions/{session_id}/video/{filename}")
def serve_video(session_id: str, filename: str, download: bool = False):
    url = pipeline.get_video_presigned_url(session_id, filename, download=download)
    return RedirectResponse(url)


app.mount(
    "/",
    StaticFiles(
        directory=os.path.join(os.path.dirname(__file__), "..", "frontend"),
        html=True,
    ),
    name="static",
)
