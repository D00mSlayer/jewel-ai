from __future__ import annotations

from abc import ABC, abstractmethod


class BaseVideoService(ABC):
    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def generate_video_clip(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        clip_duration: int,
    ) -> bytes: ...
