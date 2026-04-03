import logging
import os
import time
import urllib.request

from google.genai import types

import gemini_service

log = logging.getLogger(__name__)

VIDEO_MODEL = "veo-2.0-generate-001"
CLIP_DURATION_MIN = 5
CLIP_DURATION_MAX = 8
PROMPT_MAX_LEN = 4096  # Veo 2 has no published hard limit; 4096 chars (~1000 tokens) is a safe ceiling
_POLL_INTERVAL = 15
_POLL_TIMEOUT = 600


def is_available() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def generate_video_clip(
    image_bytes: bytes,
    mime_type: str,
    prompt: str,
    clip_duration: int = 5,
) -> bytes:
    client = gemini_service.get_client()
    duration = max(CLIP_DURATION_MIN, min(CLIP_DURATION_MAX, clip_duration))

    log.info("Veo: starting generation duration=%ds model=%s", duration, VIDEO_MODEL)

    operation = client.models.generate_videos(
        model=VIDEO_MODEL,
        prompt=prompt[:PROMPT_MAX_LEN],
        image=types.Image(image_bytes=image_bytes, mime_type=mime_type),
        config=types.GenerateVideosConfig(
            aspect_ratio="16:9",
            duration_seconds=duration,
            number_of_videos=1,
        ),
    )

    elapsed = 0
    while not operation.done:
        if elapsed >= _POLL_TIMEOUT:
            raise TimeoutError(f"Veo timed out after {_POLL_TIMEOUT}s")
        time.sleep(_POLL_INTERVAL)
        elapsed += _POLL_INTERVAL
        operation = client.operations.get(operation)
        log.info("Veo: polling elapsed=%ds done=%s", elapsed, operation.done)

    videos = operation.response.generated_videos
    if not videos:
        raise RuntimeError("Veo returned no generated videos")

    video_file = videos[0].video
    log.info("Veo: generation complete, downloading video file")

    # Try SDK download first
    try:
        data = client.files.download(file=video_file)
        # SDK may return bytes or an iterable of bytes
        if isinstance(data, bytes):
            return data
        return b"".join(data)
    except Exception as e:
        log.warning("Veo: SDK download failed (%s), trying URI fallback", e)

    # Fallback: download via URI if available
    uri = getattr(video_file, "uri", None)
    if not uri:
        raise RuntimeError("Veo: no video URI available for download")
    with urllib.request.urlopen(uri) as resp:
        return resp.read()
