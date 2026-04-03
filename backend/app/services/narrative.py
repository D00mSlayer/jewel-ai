import json
import logging
from typing import Optional

from google import genai
from google.genai import types

from app import prompts
from app.config import settings

log = logging.getLogger(__name__)

TEXT_MODEL = "gemini-2.5-flash"

_client: Optional[genai.Client] = None


def get_client() -> genai.Client:
    global _client
    if _client is None:
        if not settings.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is not set")
        _client = genai.Client(api_key=settings.gemini_api_key)
    return _client


def analyze_product_image(image_bytes: bytes, mime_type: str) -> dict:
    client = get_client()
    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=[
            prompts.product_analysis(),
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )
    return _parse_json(response.text)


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
        "\n\nBrand direction (must inform every scene):\n" + "\n".join(brand_lines)
        if brand_lines
        else ""
    )
    jewellery_name = jewellery_type_display or jewellery_type or "jewellery piece"

    if parse_scenes:
        prompt = prompts.narrative_parse_scenes(
            brief, jewellery_name, product_description, brand_context
        )
    elif jewellery_only:
        prompt = prompts.narrative_jewellery_only(
            brief, num_scenes, jewellery_name, product_description, brand_context
        )
    else:
        prompt = prompts.narrative_lifestyle(
            brief, num_scenes, jewellery_name,
            product_description, brand_context, jewellery_type,
        )

    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    return _parse_json(response.text)


def analyze_model_portrait(image_bytes: bytes, mime_type: str) -> str:
    client = get_client()
    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=[
            prompts.model_portrait(),
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
        ],
        config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )
    return response.text.strip()


def _parse_json(text: str) -> dict:
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())
