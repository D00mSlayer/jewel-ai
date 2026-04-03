import logging
import time
from typing import Optional

from google.genai import types

from app import prompts
from app.config import settings
from app.services.image.base import BaseImageService
from app.services.narrative import get_client

log = logging.getLogger(__name__)

IMAGE_MODEL = "gemini-3.1-flash-image-preview"
_MAX_RETRIES = 3
_RETRY_BACKOFF = [2, 5, 10]


class GeminiImageService(BaseImageService):
    def is_available(self) -> bool:
        return bool(settings.gemini_api_key)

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
        client = get_client()

        regen_note = (
            f"\nAdditional direction: {regeneration_note}"
            if regeneration_note
            else ""
        )

        if product_match_spec:
            product_block = (
                "JEWELLERY PIECE TO REPRODUCE EXACTLY — THIS IS THE #1 CONSTRAINT:\n"
                "Every visual property below must match the reference image precisely. "
                "Do not substitute, simplify, or improvise any detail.\n"
                f"{product_match_spec}\n"
                "A reference image of this exact piece is attached — match it "
                "character by character: same metal color, same finish, same "
                "stones, same cut, same setting, same proportions, same silhouette."
            )
        else:
            product_block = f"JEWELLERY PIECE: {product_description}"

        brand_lines = []
        if global_style:
            brand_lines.append(f"- Visual style: {global_style}")
        if brand_style:
            brand_lines.append(f"- Brand style / tone: {brand_style}")
        if mood_board:
            brand_lines.append(f"- Mood board / visual reference: {mood_board}")
        brand_block = (
            "\nBRAND DIRECTION"
            " (honor in colour palette, lighting mood, texture, atmosphere):\n"
            + "\n".join(brand_lines)
            if brand_lines
            else ""
        )

        if jewellery_only:
            prompt = prompts.scene_image_jewellery_only(
                scene, product_block, regen_note, brand_block, jewellery_type
            )
        else:
            model_line = (
                "\nMODEL: Use EXACTLY this woman — same face, skin tone, hair, "
                "and build in every scene. "
                f"Description for reference: {model_description}."
                if model_description
                else (
                    "\nMODEL: A woman in her late 20s to early 30s,"
                    " elegant and natural-looking."
                )
            )
            prompt = prompts.scene_image_lifestyle(
                scene, product_block, model_line,
                regen_note, brand_block, jewellery_type,
            )

        contents: list = [prompt]
        if model_image_bytes and model_mime_type:
            contents.append(
                types.Part.from_bytes(data=model_image_bytes, mime_type=model_mime_type)
            )
        if product_image_bytes and product_mime_type:
            contents.append(
                types.Part.from_bytes(
                    data=product_image_bytes, mime_type=product_mime_type
                )
            )

        last_error: Exception = RuntimeError(
            "Image generation failed after all retries"
        )
        for attempt in range(_MAX_RETRIES):
            try:
                response = client.models.generate_content(
                    model=IMAGE_MODEL,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_modalities=["TEXT", "IMAGE"]
                    ),
                )

                candidates = response.candidates or []
                if not candidates:
                    raise ValueError(
                        "Gemini returned no candidates (likely safety filter block)"
                    )

                for part in candidates[0].content.parts:
                    if part.inline_data is not None:
                        return part.inline_data.data, part.inline_data.mime_type, prompt

                finish_reason = getattr(candidates[0], "finish_reason", "unknown")
                raise ValueError(
                    f"Gemini returned no image part (finish_reason={finish_reason})"
                )

            except Exception as e:
                last_error = e
                if attempt < _MAX_RETRIES - 1:
                    wait = _RETRY_BACKOFF[attempt]
                    log.warning(
                        "Image generation attempt %d/%d failed (%s) — retrying in %ds",
                        attempt + 1, _MAX_RETRIES, e, wait,
                    )
                    time.sleep(wait)
                else:
                    log.error(
                        "Image generation failed after %d attempts: %s",
                        _MAX_RETRIES, e,
                    )

        raise last_error
