import logging
import os
import threading
import uuid as _uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from dotenv import load_dotenv

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import fal_service as fal
import gemini_service as gemini
import pipeline_service as pipeline
import prompts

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

MODEL_DIR = os.path.join(os.path.dirname(__file__), "model")

_model_bytes: bytes | None = None
_model_mime: str | None = None
_model_description: str | None = None


def _load_model() -> None:
    global _model_bytes, _model_mime, _model_description
    for ext in ("png", "jpg", "jpeg", "webp"):
        path = os.path.join(MODEL_DIR, f"model.{ext}")
        if os.path.exists(path):
            with open(path, "rb") as f:
                _model_bytes = f.read()
            _model_mime = f"image/{'jpeg' if ext in ('jpg', 'jpeg') else ext}"
            try:
                _model_description = gemini.analyze_model_portrait(
                    _model_bytes,
                    _model_mime,
                )
                log.info("Model reference loaded: %s", _model_description)
            except Exception as e:
                log.warning("Could not analyze model portrait: %s", e)
            return
    log.info(
        "No model reference image found in backend/model/ — "
        "scenes will use generic model description"
    )


_load_model()


class SceneUpdate(BaseModel):
    description: Optional[str] = None
    approved: Optional[bool] = None
    clip_duration: Optional[int] = None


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

    model_bytes = None if jewellery_only else _model_bytes
    model_mime = None if jewellery_only else _model_mime
    model_desc = None if jewellery_only else _model_description

    return gemini.generate_scene_image(
        scene=scene,
        product_description=product_desc,
        product_match_spec=session.get("product_match_spec"),
        product_image_bytes=product_bytes,
        product_mime_type=product_mime,
        model_image_bytes=model_bytes,
        model_mime_type=model_mime,
        model_description=model_desc,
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
    return {
        "image_backend": "gemini",
        "model_loaded": _model_bytes is not None,
        "model_description": _model_description,
    }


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
        scene.setdefault("clip_duration", 3)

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
            scene["clip_duration"] = max(
                fal.CLIP_DURATION_MIN,
                min(fal.CLIP_DURATION_MAX, update.clip_duration),
            )

        scenes_with_images = [s for s in session["scenes"] if s.get("image_filename")]
        if scenes_with_images and all(s["approved"] for s in scenes_with_images):
            session["status"] = "complete"

        pipeline.save_session(session)
    return scene


@app.get("/api/sessions/{session_id}/images/{filename}")
def serve_image(session_id: str, filename: str, download: bool = False):
    path = pipeline.get_image_path(session_id, filename)
    if not os.path.exists(path):
        raise HTTPException(404, "Image not found")
    headers = (
        {"Content-Disposition": f'attachment; filename="{filename}"'}
        if download
        else {}
    )
    return FileResponse(path, headers=headers)


_video_jobs: dict[str, dict] = {}
_video_jobs_lock = threading.Lock()


def _job_update(job_id: str, **kwargs) -> None:
    with _video_jobs_lock:
        _video_jobs[job_id].update(kwargs)


def _clip_prompt(
    scene: dict,
    jewellery_only: bool = False,
    brand_style: Optional[str] = None,
    mood_board: Optional[str] = None,
    global_style: Optional[str] = None,
) -> str:
    placement = scene.get("jewellery_placement", "")
    brand_parts = []
    if global_style:
        brand_parts.append(f"Visual style: {global_style}.")
    if brand_style:
        brand_parts.append(f"Brand tone: {brand_style}.")
    if mood_board:
        brand_parts.append(f"Mood board: {mood_board}.")
    brand_suffix = (" " + " ".join(brand_parts)) if brand_parts else ""

    if jewellery_only:
        return prompts.video_clip_jewellery_only(scene, placement, brand_suffix)
    return prompts.video_clip_lifestyle(scene, placement, brand_suffix)


def _run_video_job(
    job_id: str,
    session_id: str,
    session: dict,
    approved: list[dict],
) -> None:
    total = len(approved)
    jewellery_only = session.get("jewellery_only", False)
    done_lock = threading.Lock()
    done_n = {"v": 0}
    results: dict[str, tuple[str, int]] = {}

    def _gen_one(scene: dict):
        img_path = pipeline.get_image_path(session_id, scene["image_filename"])
        with open(img_path, "rb") as f:
            img_bytes = f.read()
        mime = "image/png" if scene["image_filename"].endswith(".png") else "image/jpeg"
        image_fal_url = fal.upload_image(img_bytes, mime)
        prompt = _clip_prompt(
            scene,
            jewellery_only=jewellery_only,
            brand_style=session.get("brand_style"),
            mood_board=session.get("mood_board"),
            global_style=session.get("global_style"),
        )
        clip_duration = int(scene.get("clip_duration") or 3)
        log.info(
            "Scene %s: clip_duration=%ds (raw value in session: %r)",
            scene["id"],
            clip_duration,
            scene.get("clip_duration"),
        )
        video_bytes = fal.generate_video_clip(
            image_fal_url,
            prompt,
            clip_duration=clip_duration,
        )
        clip_filename = pipeline.save_video_clip(session_id, scene["id"], video_bytes)
        with done_lock:
            done_n["v"] += 1
            n = done_n["v"]
            _job_update(
                job_id,
                done=n,
                message=f"Clip {n}/{total} ready — {scene.get('title', scene['id'])}",
            )
        log.info("Clip saved: %s (%ds)", clip_filename, clip_duration)
        return scene["id"], clip_filename, clip_duration

    try:
        errors: list[str] = []
        with ThreadPoolExecutor(max_workers=min(4, total)) as pool:
            future_map = {pool.submit(_gen_one, s): s for s in approved}
            for fut in as_completed(future_map):
                try:
                    sid, fname, dur = fut.result()
                    results[sid] = (fname, dur)
                except Exception as exc:
                    s = future_map[fut]
                    errors.append(f"{s['id']}: {exc}")
                    log.error("Clip failed for %s: %s", s["id"], exc)

        if errors:
            _job_update(
                job_id,
                status="error",
                message="Some clips failed: " + " | ".join(errors),
            )
            return

        clip_filenames = []
        clip_durations: list[int] = []
        for s in approved:
            if s["id"] in results:
                fname, dur = results[s["id"]]
                clip_filenames.append(fname)
                clip_durations.append(dur)

        with pipeline.session_lock(session_id):
            sess = pipeline.get_session(session_id)
            for s in sess["scenes"]:
                if s["id"] in results:
                    s["clip_filename"] = results[s["id"]][0]
            pipeline.save_session(sess)

        _job_update(job_id, message="Stitching clips…")
        final_filename = pipeline.stitch_video_clips(
            session_id,
            clip_filenames,
            clip_durations=clip_durations,
        )

        with pipeline.session_lock(session_id):
            sess = pipeline.get_session(session_id)
            sess["final_video_filename"] = final_filename
            pipeline.save_session(sess)

        _job_update(
            job_id,
            status="complete",
            done=total,
            message="Done!",
            final_video_filename=final_filename,
        )

    except Exception as exc:
        log.error("Video job %s crashed: %s", job_id, exc)
        _job_update(job_id, status="error", message=str(exc))


@app.post("/api/sessions/{session_id}/generate-video")
def generate_video(session_id: str):
    session = pipeline.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    if not fal.is_available():
        raise HTTPException(
            400,
            "FAL_KEY is required for video generation. Add it to your .env file.",
        )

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
    log.info(
        "Starting video job for %d scene(s): %s",
        len(approved),
        [s["id"] for s in approved],
    )
    if not approved:
        raise HTTPException(
            400,
            "No approved scenes with images. Generate images first, then approve them.",
        )

    job_id = str(_uuid.uuid4())
    with _video_jobs_lock:
        _video_jobs[job_id] = {
            "status": "running",
            "done": 0,
            "total": len(approved),
            "message": f"Starting — generating {len(approved)} clips in parallel…",
            "final_video_filename": None,
            "skipped_scenes": skipped,
        }

    threading.Thread(
        target=_run_video_job,
        args=(job_id, session_id, session, approved),
        daemon=True,
    ).start()

    return {"job_id": job_id, "total": len(approved), "skipped_scenes": skipped}


@app.get("/api/sessions/{session_id}/video-job/{job_id}")
def video_job_status(session_id: str, job_id: str):
    with _video_jobs_lock:
        job = _video_jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@app.get("/api/sessions/{session_id}/video/{filename}")
def serve_video(session_id: str, filename: str, download: bool = False):
    path = pipeline.get_video_path(session_id, filename)
    if not os.path.exists(path):
        raise HTTPException(404, "Video not found")
    headers = (
        {"Content-Disposition": f'attachment; filename="{filename}"'}
        if download
        else {}
    )
    return FileResponse(path, media_type="video/mp4", headers=headers)


app.mount(
    "/",
    StaticFiles(
        directory=os.path.join(os.path.dirname(__file__), "..", "frontend"),
        html=True,
    ),
    name="static",
)
