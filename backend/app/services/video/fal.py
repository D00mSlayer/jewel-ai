import logging
import urllib.request

import fal_client

from app.config import settings
from app.services.video.base import BaseVideoService

log = logging.getLogger(__name__)

VIDEO_ENDPOINT = "fal-ai/kling-video/o3/standard/image-to-video"
_PROMPT_MAX_LEN = 2500


class FalService(BaseVideoService):
    CLIP_DURATION_MIN = 3
    CLIP_DURATION_MAX = 15

    def is_available(self) -> bool:
        return bool(settings.fal_key)

    def upload_image(self, image_bytes: bytes, mime_type: str) -> str:
        if not self.is_available():
            raise ValueError("FAL_KEY is not set")
        return fal_client.upload(image_bytes, content_type=mime_type)

    def generate_video_clip(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        clip_duration: int = 3,
    ) -> bytes:
        if not self.is_available():
            raise ValueError("FAL_KEY is not set")
        image_fal_url = self.upload_image(image_bytes, mime_type)
        duration = str(
            max(self.CLIP_DURATION_MIN, min(self.CLIP_DURATION_MAX, clip_duration))
        )
        result = fal_client.subscribe(
            VIDEO_ENDPOINT,
            arguments={
                "image_url": image_fal_url,
                "prompt": prompt[:_PROMPT_MAX_LEN],
                "duration": duration,
                "aspect_ratio": "16:9",
                "enable_audio": False,
            },
        )
        video_url = result["video"]["url"]
        with urllib.request.urlopen(video_url) as resp:
            return resp.read()
