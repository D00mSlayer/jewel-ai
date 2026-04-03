"""
Video clip generation and stitching logic.
Called by the worker process — not by the FastAPI app directly.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

import fal_service as fal
import pipeline_service as pipeline
import prompts
import veo_service as veo

log = logging.getLogger(__name__)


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
    """Process a pending video job end-to-end. Called by the worker process."""
    job = pipeline.job_get(job_id)
    if not job:
        log.error("Job %s not found", job_id)
        return

    session_id = job["session_id"]
    video_backend = job.get("video_backend", "fal")

    session = pipeline.get_session(session_id)
    if not session:
        pipeline.job_update(job_id, status="error", message="Session not found")
        return

    approved = [
        s for s in session["scenes"]
        if s.get("approved") and s.get("image_filename")
    ]
    if not approved:
        pipeline.job_update(job_id, status="error", message="No approved scenes with images")
        return

    total = len(approved)
    jewellery_only = session.get("jewellery_only", False)
    done_lock = threading.Lock()
    done_n = {"v": 0}
    results: dict[str, tuple[str, int]] = {}

    def _gen_one(scene: dict):
        img_bytes = pipeline.get_image_bytes(session_id, scene["image_filename"])
        mime = "image/png" if scene["image_filename"].endswith(".png") else "image/jpeg"
        prompt = _clip_prompt(
            scene,
            jewellery_only=jewellery_only,
            brand_style=session.get("brand_style"),
            mood_board=session.get("mood_board"),
            global_style=session.get("global_style"),
        )
        clip_duration = int(scene.get("clip_duration") or 3)
        log.info(
            "Scene %s: backend=%s clip_duration=%ds",
            scene["id"],
            video_backend,
            clip_duration,
        )

        if video_backend == "veo":
            video_bytes = veo.generate_video_clip(
                img_bytes, mime, prompt, clip_duration=clip_duration,
            )
        else:
            image_fal_url = fal.upload_image(img_bytes, mime)
            video_bytes = fal.generate_video_clip(
                image_fal_url, prompt, clip_duration=clip_duration,
            )

        clip_filename = pipeline.save_video_clip(session_id, scene["id"], video_bytes)
        with done_lock:
            done_n["v"] += 1
            n = done_n["v"]
            pipeline.job_update(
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
            pipeline.job_update(
                job_id,
                status="error",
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

        with pipeline.session_lock(session_id):
            sess = pipeline.get_session(session_id)
            for s in sess["scenes"]:
                if s["id"] in results:
                    s["clip_filename"] = results[s["id"]][0]
            pipeline.save_session(sess)

        pipeline.job_update(job_id, message="Stitching clips…")
        final_filename = pipeline.stitch_video_clips(
            session_id, clip_filenames, clip_durations=clip_durations,
        )

        with pipeline.session_lock(session_id):
            sess = pipeline.get_session(session_id)
            sess["final_video_filename"] = final_filename
            pipeline.save_session(sess)

        pipeline.job_update(
            job_id,
            status="complete",
            done=total,
            message="Done!",
            final_video_filename=final_filename,
        )

    except Exception as exc:
        log.error("Video job %s crashed: %s", job_id, exc)
        pipeline.job_update(job_id, status="error", message=str(exc))
