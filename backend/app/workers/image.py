"""
Image generation job logic — called by the worker process, not the API.
"""
import logging

from app import db, storage
from app.services.image.gemini import GeminiImageService

log = logging.getLogger(__name__)
_image_svc = GeminiImageService()


def _generate(session: dict, scene: dict) -> tuple[bytes, str, str]:
    product_bytes = None
    product_mime = None
    if session.get("product_image_filename"):
        product_bytes = storage.get_upload_bytes(
            session["session_id"], session["product_image_filename"]
        )
        product_mime = session["product_image_mime"]

    return _image_svc.generate_scene_image(
        scene=scene,
        product_description=session.get("product_description"),
        product_match_spec=session.get("product_match_spec"),
        product_image_bytes=product_bytes,
        product_mime_type=product_mime,
        jewellery_only=session.get("jewellery_only", False),
        jewellery_type=session.get("jewellery_type"),
        brand_style=session.get("brand_style"),
        mood_board=session.get("mood_board"),
        global_style=session.get("global_style"),
    )


def run_image_job(job_id: str) -> None:
    """Process a pending image generation job end-to-end."""
    job = db.image_job_get(job_id)
    if not job:
        log.error("Image job %s not found", job_id)
        return

    session_id = job["session_id"]
    scene_id = job["scene_id"]

    session = db.get_session(session_id)
    if not session:
        db.image_job_update(job_id, status="error", message="Session not found")
        return

    scene = next((s for s in session["scenes"] if s["id"] == scene_id), None)
    if not scene:
        db.image_job_update(job_id, status="error", message="Scene not found")
        return

    try:
        img_bytes, mime_type, prompt = _generate(session, scene)
    except Exception as e:
        log.error("Image job %s failed: %s", job_id, e)
        db.image_job_update(job_id, status="error", message=str(e))
        return

    with db.session_lock(session_id):
        sess = db.get_session(session_id)
        s = next((s for s in sess["scenes"] if s["id"] == scene_id), None)
        if not s:
            db.image_job_update(job_id, status="error", message="Scene disappeared")
            return
        s["generation_count"] = s.get("generation_count", 0) + 1
        filename = storage.save_scene_image(
            session_id, scene_id, s["generation_count"], img_bytes, mime_type
        )
        s["image_filename"] = filename
        s["image_prompt"] = prompt
        s["approved"] = False
        sess["status"] = "images_in_progress"
        db.save_session(sess)

    db.image_job_update(job_id, status="complete", image_filename=filename, message="Image ready")
    log.info("Image job %s complete: %s", job_id, filename)
