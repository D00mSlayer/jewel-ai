import logging
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from app import db, storage
from app.services.image.gemini import GeminiImageService
from app.services.narrative import analyze_product_image, generate_narrative
from app.services.video.fal import FalService
from app.services.video.veo import VeoService

log = logging.getLogger(__name__)
router = APIRouter()

_image_svc = GeminiImageService()
_fal = FalService()
_veo = VeoService()


class VideoBackendRequest(BaseModel):
    video_backend: str


@router.post("/api/analyze-product")
async def analyze_product(product_image: UploadFile = File(...)):
    data = await product_image.read()
    mime = product_image.content_type or "image/jpeg"
    try:
        return analyze_product_image(data, mime)
    except Exception as e:
        raise HTTPException(502, f"Analysis failed: {e}")


@router.get("/api/config")
def get_config():
    return {"image_backend": "gemini"}


@router.post("/api/sessions")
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
    session = db.create_session(
        brief=brief, num_scenes=num_scenes, brand_style=brand_style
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
        storage.save_upload(sid, filename, data)
        session["product_image_filename"] = filename
        session["product_image_mime"] = product_image.content_type or f"image/{ext}"
        if _fal.is_available():
            try:
                session["product_fal_url"] = _fal.upload_image(
                    data, session["product_image_mime"]
                )
                log.info("Product image uploaded to fal CDN")
            except Exception as e:
                log.warning("Could not upload product image to fal CDN: %s", e)
        if not jewellery_type:
            try:
                analysis = analyze_product_image(data, session["product_image_mime"])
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

    db.save_session(session)
    return session


@router.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")
    return session


@router.post("/api/sessions/{session_id}/generate-narrative")
def generate_narrative_route(session_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(404, "Session not found")

    try:
        narrative = generate_narrative(
            brief=session["brief"],
            num_scenes=session["num_scenes"],
            product_description=session.get("product_description"),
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
        scene.setdefault("clip_duration", 6)

    session["status"] = "narrative_generated"
    db.save_session(session)
    return session


@router.patch("/api/sessions/{session_id}/video-backend")
def set_video_backend(session_id: str, body: VideoBackendRequest):
    if body.video_backend not in ("fal", "veo"):
        raise HTTPException(400, "video_backend must be 'fal' or 'veo'")
    with db.session_lock(session_id):
        session = db.get_session(session_id)
        if not session:
            raise HTTPException(404, "Session not found")
        session["video_backend"] = body.video_backend
        svc = _veo if body.video_backend == "veo" else _fal
        for scene in session["scenes"]:
            if scene.get("clip_duration") is not None:
                scene["clip_duration"] = max(
                    svc.CLIP_DURATION_MIN,
                    min(svc.CLIP_DURATION_MAX, scene["clip_duration"]),
                )
        db.save_session(session)
    return {"video_backend": body.video_backend}
