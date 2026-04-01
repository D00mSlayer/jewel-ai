import json
import os
import subprocess
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional

_default_storage = os.path.join(os.path.dirname(__file__), "storage")
STORAGE_DIR = os.getenv("STORAGE_DIR", _default_storage)

_session_locks: dict[str, threading.Lock] = {}
_session_locks_mu = threading.Lock()


@contextmanager
def session_lock(session_id: str):
    with _session_locks_mu:
        if session_id not in _session_locks:
            _session_locks[session_id] = threading.Lock()
        lock = _session_locks[session_id]
    with lock:
        yield


def _session_dir(session_id: str) -> str:
    return os.path.join(STORAGE_DIR, session_id)


def _session_file(session_id: str) -> str:
    return os.path.join(_session_dir(session_id), "session.json")


def create_session(
    brief: str,
    num_scenes: int,
    brand_style: Optional[str] = None,
) -> dict:
    session_id = str(uuid.uuid4())
    session = {
        "session_id": session_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "brief": brief,
        "num_scenes": num_scenes,
        "brand_style": brand_style,
        "product_image_filename": None,
        "product_image_mime": None,
        "product_fal_url": None,
        "jewellery_type": None,
        "jewellery_type_display": None,
        "product_description": None,
        "global_style": None,
        "video_title": None,
        "overall_mood": None,
        "scenes": [],
        "status": "draft",
    }
    os.makedirs(_session_dir(session_id), exist_ok=True)
    os.makedirs(os.path.join(_session_dir(session_id), "images"), exist_ok=True)
    save_session(session)
    return session


def get_session(session_id: str) -> Optional[dict]:
    path = _session_file(session_id)
    if not os.path.exists(path):
        return None
    with open(path, "r") as f:
        return json.load(f)


def save_session(session: dict) -> None:
    path = _session_file(session["session_id"])
    with open(path, "w") as f:
        json.dump(session, f, indent=2)


def save_upload(session_id: str, filename: str, data: bytes) -> str:
    path = os.path.join(_session_dir(session_id), filename)
    with open(path, "wb") as f:
        f.write(data)
    return filename


def get_upload_bytes(session_id: str, filename: str) -> Optional[bytes]:
    path = os.path.join(_session_dir(session_id), filename)
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def save_scene_image(
    session_id: str,
    scene_id: str,
    generation_count: int,
    image_bytes: bytes,
    mime_type: str,
) -> str:
    ext = "png" if "png" in mime_type else "jpg"
    filename = f"{scene_id}_gen{generation_count}.{ext}"
    path = os.path.join(_session_dir(session_id), "images", filename)
    with open(path, "wb") as f:
        f.write(image_bytes)
    return filename


def get_image_path(session_id: str, filename: str) -> str:
    return os.path.join(_session_dir(session_id), "images", filename)


def _videos_dir(session_id: str) -> str:
    path = os.path.join(_session_dir(session_id), "videos")
    os.makedirs(path, exist_ok=True)
    return path


def save_video_clip(session_id: str, scene_id: str, video_bytes: bytes) -> str:
    filename = f"{scene_id}_clip.mp4"
    path = os.path.join(_videos_dir(session_id), filename)
    with open(path, "wb") as f:
        f.write(video_bytes)
    return filename


def get_video_path(session_id: str, filename: str) -> str:
    return os.path.join(_videos_dir(session_id), filename)


def stitch_video_clips(
    session_id: str,
    clip_filenames: list[str],
    clip_durations: list[int] | None = None,
) -> str:
    vdir = os.path.abspath(_videos_dir(session_id))
    durations = clip_durations or [3] * len(clip_filenames)
    n = len(clip_filenames)

    cmd = ["ffmpeg", "-y"]
    for name in clip_filenames:
        cmd += ["-i", os.path.join(vdir, name)]

    trim_parts = ";".join(
        f"[{i}:v]trim=end={dur},setpts=PTS-STARTPTS[v{i}]"
        for i, dur in enumerate(durations)
    )
    concat_in = "".join(f"[v{i}]" for i in range(n))
    filter_complex = f"{trim_parts};{concat_in}concat=n={n}:v=1[vout]"

    out_filename = "final_video.mp4"
    out_path = os.path.join(vdir, out_filename)

    cmd += [
        "-filter_complex", filter_complex,
        "-map", "[vout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        out_path,
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed:\n{result.stderr[-2000:]}")

    return out_filename
