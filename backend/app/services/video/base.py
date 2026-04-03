from __future__ import annotations

from abc import ABC, abstractmethod


class BaseVideoService(ABC):
    @abstractmethod
    def is_available(self) -> bool:
        """Return True when the provider is configured and ready to use."""

    @abstractmethod
    def generate_video_clip(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        clip_duration: int,
    ) -> bytes:
        """Generate and return a video clip as raw bytes."""
