import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from app import db, prompts, storage
from app.services.video.fal import FalService
from app.services.video.veo import VeoService

log = logging.getLogger(__name__)

_fal = FalService()
_veo = VeoService()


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


def run_video_job(job_id: str) -> None:
    """Process a pending video job end-to-end."""
    job = db.video_job_get(job_id)
    if not job:
        log.error("Video job %s not found", job_id)
        return

    session_id = job["session_id"]
    video_backend = job["video_backend"]

    session = db.get_session(session_id)
    if not session:
        db.video_job_update(job_id, status="error", message="Session not found")
        return

    approved = [
        s for s in session["scenes"]
        if s.get("approved") and s.get("image_filename")
    ]
    if not approved:
        db.video_job_update(
            job_id, status="error", message="No approved scenes with images"
        )
        return

    total = len(approved)
    jewellery_only = session.get("jewellery_only", False)
    done_lock = threading.Lock()
    done_count = {"n": 0}
    results: dict[str, tuple[str, int]] = {}

    def _gen_one(scene: dict):
        img_bytes = storage.get_image_bytes(session_id, scene["image_filename"])
        mime = "image/png" if scene["image_filename"].endswith(".png") else "image/jpeg"
        prompt = _clip_prompt(
            scene,
            jewellery_only=jewellery_only,
            brand_style=session.get("brand_style"),
            mood_board=session.get("mood_board"),
            global_style=session.get("global_style"),
        )
        clip_duration = int(scene.get("clip_duration") or 6)
        log.info(
            "Scene %s: backend=%s duration=%ds",
            scene["id"], video_backend, clip_duration,
        )

        if video_backend == "veo":
            video_bytes = _veo.generate_video_clip(
                img_bytes, mime, prompt, clip_duration=clip_duration
            )
        else:
            video_bytes = _fal.generate_video_clip(
                img_bytes, mime, prompt, clip_duration=clip_duration
            )

        clip_filename = storage.save_video_clip(session_id, scene["id"], video_bytes)
        with done_lock:
            done_count["n"] += 1
            n = done_count["n"]
            db.video_job_update(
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
            db.video_job_update(
                job_id, status="error",
                message="Some clips failed: " + " | ".join(errors),
            )
            return

        clip_filenames: list[str] = []
        clip_durations: list[int] = []
        for s in approved:
            if s["id"] in results:
                fname, dur = results[s["id"]]
                clip_filenames.append(fname)
                clip_durations.append(dur)

        with db.session_lock(session_id):
            sess = db.get_session(session_id)
            for s in sess["scenes"]:
                if s["id"] in results:
                    s["clip_filename"] = results[s["id"]][0]
            db.save_session(sess)

        db.video_job_update(job_id, message="Stitching clips…")
        final_filename = storage.stitch_video_clips(
            session_id, clip_filenames, clip_durations=clip_durations
        )

        with db.session_lock(session_id):
            sess = db.get_session(session_id)
            sess["final_video_filename"] = final_filename
            db.save_session(sess)

        db.video_job_update(
            job_id,
            status="complete",
            done=total,
            message="Done!",
            final_video_filename=final_filename,
        )

    except Exception as exc:
        log.error("Video job %s crashed: %s", job_id, exc)
        db.video_job_update(job_id, status="error", message=str(exc))
