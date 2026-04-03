from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional


class BaseImageService(ABC):
    @abstractmethod
    def is_available(self) -> bool:
        """Return True when the provider is configured and ready to use."""

    @abstractmethod
    def generate_scene_image(
        self,
        scene: dict,
        product_description: str,
        product_match_spec: Optional[str] = None,
        product_image_bytes: Optional[bytes] = None,
        product_mime_type: Optional[str] = None,
        model_image_bytes: Optional[bytes] = None,
        model_mime_type: Optional[str] = None,
        model_description: Optional[str] = None,
        regeneration_note: Optional[str] = None,
        jewellery_only: bool = False,
        jewellery_type: Optional[str] = None,
        brand_style: Optional[str] = None,
        mood_board: Optional[str] = None,
        global_style: Optional[str] = None,
    ) -> tuple[bytes, str, str]:
        """Generate a scene image. Returns (image_bytes, mime_type, prompt)."""
