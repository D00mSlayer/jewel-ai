import logging
import time
import urllib.request

from google.genai import types

from app.config import settings
from app.services.narrative import get_client
from app.services.video.base import BaseVideoService

log = logging.getLogger(__name__)

VIDEO_MODEL = "veo-3.1-lite-generate-preview"
_POLL_INTERVAL = 15
_POLL_TIMEOUT = 600
_PROMPT_MAX_LEN = 4096
_VALID_DURATIONS = [4, 6, 8]  # veo-3.1-lite only accepts these discrete values


def _snap_duration(seconds: int) -> int:
    return min(_VALID_DURATIONS, key=lambda d: abs(d - seconds))


class VeoService(BaseVideoService):
    CLIP_DURATION_MIN = 4
    CLIP_DURATION_MAX = 8

    def is_available(self) -> bool:
        return bool(settings.gemini_api_key)

    def generate_video_clip(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        clip_duration: int = 6,
    ) -> bytes:
        client = get_client()
        duration = _snap_duration(clip_duration)

        log.info("Veo: starting generation duration=%ds model=%s", duration, VIDEO_MODEL)

        operation = client.models.generate_videos(
            model=VIDEO_MODEL,
            prompt=prompt[:_PROMPT_MAX_LEN],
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

        try:
            data = client.files.download(file=video_file)
            if isinstance(data, bytes):
                return data
            return b"".join(data)
        except Exception as e:
            log.warning("Veo: SDK download failed (%s), trying URI fallback", e)

        uri = getattr(video_file, "uri", None)
        if not uri:
            raise RuntimeError("Veo: no video URI available for download")
        with urllib.request.urlopen(uri) as resp:
            return resp.read()
