import json
import logging
import os
import time
from typing import Optional

from google import genai
from google.genai import types

import prompts

log = logging.getLogger(__name__)

_IMAGE_MAX_RETRIES = 3
_IMAGE_RETRY_BACKOFF = [2, 5, 10]

_client: Optional[genai.Client] = None


def get_client() -> genai.Client:
    global _client
    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            raise ValueError("GEMINI_API_KEY environment variable is not set")
        _client = genai.Client(api_key=api_key)
    return _client


# TEXT_MODEL = "gemini-2.5-flash"
TEXT_MODEL = "gemini-2.5-flash-lite"
# IMAGE_MODEL = "gemini-3.1-flash-image-preview"
IMAGE_MODEL = "gemini-2.5-flash-image"


def analyze_product_image(image_bytes: bytes, mime_type: str) -> dict:
    client = get_client()
    image_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=[prompts.product_analysis(), image_part],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )
    raw = response.text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


def generate_narrative(
    brief: str,
    num_scenes: int,
    product_description: str,
    jewellery_type: Optional[str] = None,
    jewellery_type_display: Optional[str] = None,
    brand_style: Optional[str] = None,
    mood_board: Optional[str] = None,
    jewellery_only: bool = False,
    parse_scenes: bool = False,
) -> dict:
    client = get_client()

    brand_lines = []
    if brand_style:
        brand_lines.append(f"- Brand style / tone: {brand_style}")
    if mood_board:
        brand_lines.append(f"- Mood board / visual reference: {mood_board}")
    brand_context = (
        "\n\nBrand direction (must inform every scene):\n"
        + "\n".join(brand_lines)
        if brand_lines
        else ""
    )
    jewellery_name = jewellery_type_display or jewellery_type or "jewellery piece"

    if parse_scenes:
        prompt = prompts.narrative_parse_scenes(
            brief,
            jewellery_name,
            product_description,
            brand_context,
        )
    elif jewellery_only:
        prompt = prompts.narrative_jewellery_only(
            brief,
            num_scenes,
            jewellery_name,
            product_description,
            brand_context,
        )
    else:
        prompt = prompts.narrative_lifestyle(
            brief,
            num_scenes,
            jewellery_name,
            product_description,
            brand_context,
            jewellery_type,
        )

    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )

    raw = response.text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


def analyze_model_portrait(image_bytes: bytes, mime_type: str) -> str:
    client = get_client()
    image_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=[prompts.model_portrait(), image_part],
        config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )
    return response.text.strip()


def generate_scene_image(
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
            f"JEWELLERY PIECE TO REPRODUCE EXACTLY — THIS IS THE #1 CONSTRAINT:\n"
            f"Every visual property below must match the reference image precisely. "
            f"Do not substitute, simplify, or improvise any detail.\n"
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
        "\nBRAND DIRECTION (honor in colour palette, lighting mood, texture, "
        "atmosphere):\n"
        + "\n".join(brand_lines)
        if brand_lines
        else ""
    )

    if jewellery_only:
        prompt = prompts.scene_image_jewellery_only(
            scene,
            product_block,
            regen_note,
            brand_block,
            jewellery_type,
        )
    else:
        model_line = (
            "\nMODEL: Use EXACTLY this woman — same face, skin tone, hair, "
            "and build in every scene. "
            f"Description for reference: {model_description}."
            if model_description
            else "\nMODEL: A woman in her late 20s to early 30s, elegant and "
            "natural-looking."
        )
        prompt = prompts.scene_image_lifestyle(
            scene,
            product_block,
            model_line,
            regen_note,
            brand_block,
            jewellery_type,
        )

    contents: list = [prompt]
    if model_image_bytes and model_mime_type:
        contents.append(
            types.Part.from_bytes(data=model_image_bytes, mime_type=model_mime_type)
        )
    if product_image_bytes and product_mime_type:
        contents.append(
            types.Part.from_bytes(data=product_image_bytes, mime_type=product_mime_type)
        )

    last_error: Exception = RuntimeError("Image generation failed after all retries")
    for attempt in range(_IMAGE_MAX_RETRIES):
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
            if attempt < _IMAGE_MAX_RETRIES - 1:
                wait = _IMAGE_RETRY_BACKOFF[attempt]
                log.warning(
                    "Image generation attempt %d/%d failed (%s) — retrying in %ds",
                    attempt + 1,
                    _IMAGE_MAX_RETRIES,
                    e,
                    wait,
                )
                time.sleep(wait)
            else:
                log.error(
                    "Image generation failed after %d attempts: %s",
                    _IMAGE_MAX_RETRIES,
                    e,
                )

    raise last_error
