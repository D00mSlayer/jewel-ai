import logging
import os
import urllib.request

import fal_client

log = logging.getLogger(__name__)

VIDEO_ENDPOINT = "fal-ai/kling-video/o3/standard/image-to-video"
CLIP_DURATION_MIN = 3
CLIP_DURATION_MAX = 15
PROMPT_MAX_LEN = 2500  # fal.ai Kling o3 documented limit


def is_available() -> bool:
    return bool(os.getenv("FAL_KEY", "").strip())


def _ensure_key() -> None:
    key = os.getenv("FAL_KEY", "")
    if not key:
        raise ValueError("FAL_KEY is not set in .env")
    os.environ["FAL_KEY"] = key


def upload_image(image_bytes: bytes, mime_type: str) -> str:
    _ensure_key()
    return fal_client.upload(image_bytes, content_type=mime_type)


def generate_video_clip(
    image_fal_url: str,
    prompt: str,
    clip_duration: int = 3,
) -> bytes:
    _ensure_key()
    duration = str(max(CLIP_DURATION_MIN, min(CLIP_DURATION_MAX, clip_duration)))
    args: dict = {
        "image_url": image_fal_url,
        "prompt": prompt[:PROMPT_MAX_LEN],
        "duration": duration,
        "aspect_ratio": "16:9",
        "enable_audio": False,
    }

    result = fal_client.subscribe(VIDEO_ENDPOINT, arguments=args)
    video_url = result["video"]["url"]
    with urllib.request.urlopen(video_url) as resp:
        return resp.read()
