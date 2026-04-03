import logging
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from app import db, storage
from app.services.video.fal import FalService
from app.services.video.veo import VeoService

log = logging.getLogger(__name__)
router = APIRouter()

_veo = VeoService()
_fal = FalService()


class SceneUpdate(BaseModel):
    description: Optional[str] = None
    approved: Optional[bool] = None
    clip_duration: Optional[int] = None


@router.post("/api/sessions/{session_id}/scenes/{scene_id}/generate-image")
def generate_image(session_id: str, scene_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    scene = next((s for s in session["scenes"] if s["id"] == scene_id), None)
    if not scene:
        raise HTTPException(404, "Scene not found")

    job_id = str(uuid.uuid4())
    db.image_job_create(
        job_id, session_id, scene_id, f"Queued — {scene.get('title', scene_id)}"
    )
    return {"job_id": job_id, "scene_id": scene_id}


@router.post("/api/sessions/{session_id}/scenes/{scene_id}/regenerate")
def regenerate_image(session_id: str, scene_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    scene = next((s for s in session["scenes"] if s["id"] == scene_id), None)
    if not scene:
        raise HTTPException(404, "Scene not found")

    job_id = str(uuid.uuid4())
    db.image_job_create(
        job_id, session_id, scene_id,
        f"Queued — regenerating {scene.get('title', scene_id)}",
    )
    return {"job_id": job_id, "scene_id": scene_id}


@router.get("/api/sessions/{session_id}/image-job/{job_id}")
def image_job_status(session_id: str, job_id: str):
    job = db.image_job_get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.patch("/api/sessions/{session_id}/scenes/{scene_id}")
def update_scene(session_id: str, scene_id: str, update: SceneUpdate):
    with db.session_lock(session_id):
        session = db.get_session(session_id)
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
            svc = _veo if backend == "veo" else _fal
            scene["clip_duration"] = max(
                svc.CLIP_DURATION_MIN, min(svc.CLIP_DURATION_MAX, update.clip_duration)
            )

        scenes_with_images = [s for s in session["scenes"] if s.get("image_filename")]
        if scenes_with_images and all(s["approved"] for s in scenes_with_images):
            session["status"] = "complete"

        db.save_session(session)
    return scene


@router.get("/api/sessions/{session_id}/images/{filename}")
def serve_image(session_id: str, filename: str, download: bool = False):
    url = storage.get_image_presigned_url(session_id, filename, download=download)
    return RedirectResponse(url)
