def product_analysis() -> str:
    return (
        "You are a master jewellery expert and gemologist. Analyze this product image with extreme precision — "
        "every visual detail matters because this description will be used to recreate the exact piece in AI image generation.\n\n"
        "Return ONLY valid JSON — no markdown, no extra text:\n"
        "{\n"
        '  "type": "canonical type — exactly one of: necklace, bracelet, ring, earrings, bangle, anklet, brooch, pendant, cuff, chain",\n'
        '  "display_name": "specific product name, e.g. Diamond Tennis Bracelet or Pearl Drop Earrings",\n'
        '  "description": "2-3 sentence overview for context: what it is, its character, how it looks overall",\n'
        '  "match_spec": "Ultra-precise visual specification for exact reproduction. Cover ALL of the following in dense detail: '
        "(1) METAL — exact color (yellow gold / rose gold / white gold / silver / platinum), finish (high-polish mirror / matte / brushed / hammered / satin / oxidised), visible texture; "
        "(2) STONES — type (diamond / sapphire / emerald / pearl / etc.), cut (round brilliant / emerald cut / pear / oval / marquise / baguette / cabochon / etc.), color, approximate size relative to setting, total number or arrangement pattern, setting style (pavé / bezel / prong-claw / channel / flush / tension); "
        "(3) FORM — overall silhouette and shape, link style for chains/bracelets (cable / curb / box / figaro / tennis / etc.), band width impression, any structural elements (hinge, clasp type, bail shape); "
        "(4) SURFACE DETAILS — engravings, filigree, milgrain edges, patterns, motifs, any logos or hallmarks visible; "
        "(5) DISTINCTIVE FEATURES — the 2-3 most unique visual characteristics that distinguish THIS exact piece from all similar pieces. "
        'Be specific enough that a goldsmith could recreate it without seeing the image."\n'
        "}\n\n"
        "If the image does not show jewellery, set type to unknown and match_spec to empty string."
    )


def model_portrait() -> str:
    return (
        "Describe this person concisely for use in an image generation prompt. "
        "Include: gender, approximate age range, hair color and style, skin tone, "
        "and one or two distinctive facial features. "
        "Write as a compact descriptive phrase, e.g. "
        "'a woman in her early 30s with warm olive skin, dark shoulder-length wavy hair, and strong brows'. "
        "Maximum 35 words. No full sentences — just the descriptive phrase."
    )


def narrative_parse_scenes(
    brief: str,
    jewellery_name: str,
    product_description: str,
    brand_context: str,
) -> str:
    return f"""You are a production assistant converting a pre-written scene narrative into structured JSON for a luxury jewellery video pipeline.

The user has ALREADY written their complete scene-by-scene breakdown. Your ONLY job is to faithfully extract and translate each scene into the required JSON format.
DO NOT rewrite scenes. DO NOT invent new scenes. DO NOT change directions. Honor every instruction exactly as written.

User's pre-written narrative:
{brief}

Jewellery being featured:
- Name: {jewellery_name}
- Details: {product_description}{brand_context}

Extract every scene the user has described. Map their directions faithfully:
- title: their scene heading or title
- description: their visual description — what the camera sees, what happens
- setting: their setting and environment notes
- mood: their "feel", tone, or emotional direction
- lighting: their lighting instructions
- camera_angle: combine their shot type, angle, and camera movement into one description
- jewellery_placement: extract from their focus notes, visual notes, and what they say about the jewellery's position and visibility

Return ONLY valid JSON (no markdown fences):
{{
  "video_title": "Short title derived from their narrative (4–6 words)",
  "overall_mood": "One-line mood derived from their tone/pacing notes",
  "global_style": "Compact style prefix for image generation — derived faithfully from their lighting and tone, e.g. 'bright natural sunlight, clean white minimal interior, quiet luxury aesthetic, shallow depth of field, film grain'",
  "scenes": [
    {{
      "id": "scene_1",
      "title": "Their scene title",
      "description": "Their exact visual description — what the camera sees and what happens",
      "setting": "Their setting and environment",
      "mood": "Their feel / tone for this scene",
      "lighting": "Their lighting instructions for this scene",
      "camera_angle": "Their shot type + angle + camera movement combined",
      "jewellery_placement": "How the jewellery is positioned and visible based on their description",
      "duration_seconds": 7
    }}
  ]
}}"""


def narrative_jewellery_only(
    brief: str,
    num_scenes: int,
    jewellery_name: str,
    product_description: str,
    brand_context: str,
) -> str:
    return f"""You are a cinematographer breaking down a single jewellery shoot into {num_scenes} camera shots for a luxury video ad — NO people, NO models, NO hands.

Creative brief (this is the ONE scenario — all scenes must stay within it):
{brief}

Jewellery being featured:
- Name: {jewellery_name}
- Details: {product_description}{brand_context}

YOUR JOB: The brief describes one specific environment or moment. Do NOT invent new settings or stray from it. Instead, break that single scenario into {num_scenes} distinct shots — vary camera distance, angle, and framing while the environment remains the same throughout.

Shot progression (adapt to the brief's scenario):
1. Establish the scene — wide or medium: jewellery in its described environment, full context visible
2. Move closer — medium close-up: jewellery prominent, environment as recognisable background
3. Extreme macro — fill the frame: a single facet, gemstone, or detail from the brief's scenario
4. (If more scenes) Return to medium with a fresh angle that reveals something new about the light or setting

Rules — CRITICAL:
- Every scene must describe the SAME setting from the brief — same surface, same light source, same environment
- The only thing that changes between scenes is camera position, distance, and framing
- At least one scene must be an extreme macro (facets, gem brilliance, metal texture filling the frame)
- NO people, NO models, NO body parts in any scene
- jewellery_placement: describe EXACTLY how the piece sits/rests in THIS specific setting, how the light from the brief hits it at this angle
- Lighting must come from the source described in the brief — don't invent new light sources

Return ONLY valid JSON (no markdown fences):
{{
  "video_title": "Short evocative title (4–6 words)",
  "overall_mood": "One-line mood descriptor",
  "global_style": "Compact image-generation style prefix shared across all scenes, derived directly from the brief's setting and light — e.g. 'shallow glass plate, soft water ripples, dancing sunlight reflections, luxury still-life product photography, shallow depth of field'",
  "scenes": [
    {{
      "id": "scene_1",
      "title": "Short evocative title (3–5 words)",
      "description": "2–3 sentences: exactly what the viewer sees at THIS camera position — the jewellery, the specific detail of the setting visible from here, the light",
      "setting": "Same core setting from the brief — specify which part of it is visible from this shot",
      "mood": "Emotional quality of this shot",
      "lighting": "The light source from the brief — how it hits the jewellery at this specific angle",
      "camera_angle": "Camera position, distance, lens feel — wide / medium / close-up / extreme macro",
      "jewellery_placement": "EXACTLY how the jewellery sits in the setting, how it catches the brief's light at this camera angle, sparkle and scale in frame",
      "duration_seconds": 7
    }}
  ]
}}"""


def narrative_lifestyle(
    brief: str,
    num_scenes: int,
    jewellery_name: str,
    product_description: str,
    brand_context: str,
    jewellery_type: str,
) -> str:
    return f"""You are a cinematographer breaking down a single jewellery lifestyle shoot into {num_scenes} camera shots for a luxury video ad.

Creative brief (this is the ONE scenario — all scenes must stay within it):
{brief}

Jewellery being featured:
- Name: {jewellery_name}
- Details: {product_description}{brand_context}

YOUR JOB: The brief describes one specific setting, mood, or moment. Do NOT invent new locations or stray from it. Instead, break that single scenario into {num_scenes} distinct shots — vary camera distance, angle, and framing while the environment and model remain consistent throughout.

Shot progression (adapt to the brief's scenario):
1. Establish — wider lifestyle shot: model in the described environment, jewellery visible and prominent
2. Move in — medium close-up: jewellery clearly the focus, model/setting as context
3. Extreme macro — fill the frame: jewellery detail, facets, gem brilliance; model blurred or cropped out
4. (If more scenes) Fresh angle that shows both the model and jewellery in a new way within the same setting

Rules — CRITICAL:
- Every scene must describe the SAME location, environment, and light source from the brief — same setting throughout
- The only thing that changes between scenes is camera position, distance, and framing
- At least one scene must be an extreme macro (jewellery only — facets, gem, metal texture filling the frame)
- Model's hands are ALWAYS relaxed — never touching, adjusting, or pointing at the jewellery
- The model wears ONLY this {jewellery_type or 'jewellery'} — no other jewellery of the same type
- jewellery_placement: describe EXACTLY where the jewellery sits on the body in THIS setting, how the light from the brief hits it at this camera angle
- Lighting must come from the source described in the brief — don't invent new light sources

Return ONLY valid JSON (no markdown fences):
{{
  "video_title": "Short evocative title (4–6 words)",
  "overall_mood": "One-line mood descriptor",
  "global_style": "Compact image-generation style prefix shared across all scenes, derived directly from the brief's setting and light — e.g. 'golden-hour poolside, warm backlight, luxury jewellery campaign, Vogue India aesthetic, shallow depth of field, film grain'",
  "scenes": [
    {{
      "id": "scene_1",
      "title": "Short evocative title (3–5 words)",
      "description": "2–3 sentences: exactly what the viewer sees at THIS camera position — model's pose/expression, what part of the setting is visible, how the jewellery catches the light",
      "setting": "Same core setting from the brief — specify which part of it is visible from this shot distance",
      "mood": "Emotional quality of this shot",
      "lighting": "The light source from the brief — direction, quality, colour temperature at this specific angle",
      "camera_angle": "Camera position, distance, lens feel — wide / medium / close-up / extreme macro",
      "jewellery_placement": "EXACTLY where the jewellery is on the body, how it catches the brief's light at this camera angle, how prominent it is in frame",
      "duration_seconds": 7
    }}
  ]
}}"""


_EXCLUSIVITY: dict[str, str] = {
    "necklace": "She wears ONLY this necklace — absolutely no other necklaces, chains, or pendants around her neck.",
    "bracelet": "She wears ONLY this bracelet — absolutely no other bracelets, bangles, or wrist adornments on either arm.",
    "ring": "She wears ONLY this ring — on one finger only, no other rings on any finger of either hand.",
    "earrings": "She wears ONLY these earrings — absolutely no other earrings.",
    "bangle": "She wears ONLY this bangle — absolutely no other bangles or bracelets on either arm.",
    "anklet": "She wears ONLY this anklet — absolutely no other ankle chains or anklets.",
    "brooch": "She wears ONLY this brooch — absolutely no other brooches or pins on her clothing.",
    "pendant": "She wears ONLY this pendant — absolutely no other necklaces or pendants.",
    "cuff": "She wears ONLY this cuff — absolutely no other cuffs or bracelets.",
    "chain": "She wears ONLY this chain — absolutely no other necklaces or chains.",
}


def _exclusivity_line(jewellery_type: str | None) -> str:
    return _EXCLUSIVITY.get(
        (jewellery_type or "").lower(),
        (
            f"She wears ONLY this {jewellery_type} and no other jewellery "
            "of the same type."
        )
        if jewellery_type
        else "",
    )


_BRACELET_TYPES = {"bracelet", "bangle", "cuff", "anklet"}


def _bracelet_fit_line(jewellery_type: str | None) -> str:
    if (jewellery_type or "").lower() in _BRACELET_TYPES:
        return (
            "\n- No extender chain, no hanging links, no excess chain at the clasp — "
            "the piece fits exactly as shown in the reference with no slack or dangling segments"
        )
    return ""


def scene_image_jewellery_only(
    scene: dict,
    product_block: str,
    regen_note: str,
    brand_block: str,
    jewellery_type: str | None = None,
) -> str:
    return f"""{product_block}

— — —

Create a luxury jewellery product photograph exactly as specified above — NO people, NO models, NO hands, NO body parts.

SCENE: {scene['title']}
VISUAL: {scene['description']}
SETTING: {scene['setting']}
LIGHTING: {scene['lighting']}
CAMERA: {scene['camera_angle']}
MOOD: {scene['mood']}
JEWELLERY DISPLAY: {scene.get('jewellery_placement', 'jewellery displayed prominently in the setting')}
{regen_note}{brand_block}

RENDERING REQUIREMENTS:
- Reproduce the jewellery piece with perfect fidelity — every facet, stone, metal surface, and detail must match the reference
- Tack sharp on the jewellery — zero softness, zero motion blur
- Jewellery must be prominent and fill a significant portion of the frame
- Lighting must make it sparkle and gleam exactly as it does in reality
- Luxury still-life product photography — Cartier catalogue quality
- Shot on medium format: exquisite detail, beautiful bokeh backgrounds
- 16:9 landscape composition — no text, no watermarks{_bracelet_fit_line(jewellery_type)}"""


def scene_image_lifestyle(
    scene: dict,
    product_block: str,
    model_line: str,
    regen_note: str,
    brand_block: str,
    jewellery_type: str | None = None,
) -> str:
    return f"""{product_block}

— — —

Create a professional jewellery lifestyle advertising photograph exactly as specified above.

SCENE: {scene['title']}
VISUAL: {scene['description']}
SETTING: {scene['setting']}
LIGHTING: {scene['lighting']}
CAMERA: {scene['camera_angle']}
MOOD: {scene['mood']}
JEWELLERY PLACEMENT: {scene.get('jewellery_placement', 'worn naturally by the subject, clearly visible')}
{model_line}
{regen_note}{brand_block}

RENDERING REQUIREMENTS:
- Reproduce the jewellery piece with perfect fidelity — the generated piece must match the reference image exactly: same metal color, finish, stones, cut, setting, proportions, silhouette
- Jewellery is the SOLE HERO — tack sharp with maximum optical clarity at all times
- Every facet, gemstone, metal texture, and surface detail must be crisply rendered
- Jewellery must be prominently sized in frame — never small, never peripheral
- Lighting makes the jewellery sparkle and gleam — diamonds catch light brilliantly, gold glows
- MODEL CONTINUITY: woman's face, hair, and skin tone must match the reference photo exactly
- Photorealistic, cinematic quality — luxury brand aesthetic (Cartier / Tiffany / Van Cleef & Arpels)
- Shot on medium format camera — rich, natural colour grading
- {_exclusivity_line(jewellery_type)}
- Hands relaxed — never holding or touching the jewellery
- 16:9 landscape composition — no text, no watermarks{_bracelet_fit_line(jewellery_type)}"""


def video_clip_jewellery_only(scene: dict, placement: str, brand_suffix: str) -> str:
    return (
        f"{scene.get('title', 'Jewellery scene')}. "
        f"{scene.get('description', '')} "
        f"Setting: {scene.get('setting', '')}. "
        f"Camera: {scene.get('camera_angle', '')}. "
        f"{('Jewellery display: ' + placement + '. ') if placement else ''}"
        f"NO people, NO models, NO hands — purely the jewellery in its environment. "
        f"The jewellery is the absolute focal point — camera focus locked on it at all times, "
        f"pin-sharp clarity on every facet and gemstone throughout the entire clip, never blurry. "
        f"Subtle cinematic camera motion: slow drift, gentle orbit, or graceful push-in. "
        f"Luxury jewellery product photography, photorealistic.{brand_suffix}"
    )[:2500]


def video_clip_lifestyle(scene: dict, placement: str, brand_suffix: str) -> str:
    return (
        f"{scene.get('title', 'Jewellery scene')}. "
        f"{scene.get('description', '')} "
        f"Setting: {scene.get('setting', '')}. "
        f"Camera: {scene.get('camera_angle', '')}. "
        f"{('Jewellery: ' + placement + '. ') if placement else ''}"
        f"The jewellery is the absolute focal point — camera focus locked on the jewellery at all times, "
        f"pin-sharp clarity on every facet and gemstone throughout the entire clip, never blurry. "
        f"Subtle cinematic camera motion. Luxury jewellery advertisement, photorealistic.{brand_suffix}"
    )[:2500]
