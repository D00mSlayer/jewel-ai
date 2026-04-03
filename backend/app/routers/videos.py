import logging
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse

from app import db, storage
from app.services.video.fal import FalService
from app.services.video.veo import VeoService

log = logging.getLogger(__name__)
router = APIRouter()

_veo = VeoService()
_fal = FalService()


@router.post("/api/sessions/{session_id}/generate-video")
def generate_video(session_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")

    video_backend = session.get("video_backend", "fal")
    if video_backend == "veo":
        if not _veo.is_available():
            raise HTTPException(400, "GEMINI_API_KEY is required for Veo generation.")
    else:
        if not _fal.is_available():
            raise HTTPException(400, "FAL_KEY is required for Kling/fal.ai generation.")

    approved = [
        s for s in session["scenes"]
        if s.get("approved") and s.get("image_filename")
    ]
    skipped = [
        s["id"] for s in session["scenes"]
        if s.get("approved") and not s.get("image_filename")
    ]
    if skipped:
        log.warning("Skipping scenes (no image): %s", skipped)
    if not approved:
        raise HTTPException(
            400,
            "No approved scenes with images. Generate images first, then approve them.",
        )

    backend_label = "Veo 3.1 Lite" if video_backend == "veo" else "Kling"
    job_id = str(uuid.uuid4())
    db.video_job_create(
        job_id=job_id,
        session_id=session_id,
        video_backend=video_backend,
        total=len(approved),
        message=f"Queued — {len(approved)} clips via {backend_label}…",
        skipped_scene_ids=skipped,
    )
    log.info(
        "Queued video job %s (%s, %d scenes)", job_id, backend_label, len(approved)
    )
    return {"job_id": job_id, "total": len(approved), "skipped_scenes": skipped}


@router.get("/api/sessions/{session_id}/video-job/{job_id}")
def video_job_status(session_id: str, job_id: str):
    job = db.video_job_get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.get("/api/sessions/{session_id}/video/{filename}")
def serve_video(session_id: str, filename: str, download: bool = False):
    url = storage.get_video_presigned_url(session_id, filename, download=download)
    return RedirectResponse(url)
