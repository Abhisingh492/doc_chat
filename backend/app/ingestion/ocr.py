"""OCR and image description with the Groq vision model."""

from __future__ import annotations

import base64

from app.config import get_settings
from app.llm.groq_client import LLMResult, get_llm
from app.llm.prompts import get_prompt
from app.observability.tracing import Obs

PAGE_DESCRIPTION = (
    "one short sentence describing non-text visual elements (charts, photos, stamps, signatures), "
    "or an empty string if there are none."
)
IMAGE_DESCRIPTION = (
    "2-4 sentences describing what the image shows (kind of document or photo, charts and what they "
    "plot, notable visual elements, colours or layout) so questions about the image can be answered."
)


async def ocr_image(
    jpeg: bytes, *, context: str, describe_fully: bool, obs: Obs, deadline: float | None, name: str
) -> tuple[str, str, LLMResult]:
    """Returns (text, description, llm_result)."""
    s = get_settings()
    bundle = get_prompt("docchat-ocr")
    messages = bundle.messages(
        context=context,
        description_instruction=IMAGE_DESCRIPTION if describe_fully else PAGE_DESCRIPTION,
    )
    data_url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
    user = messages[-1]
    user["content"] = [
        {"type": "text", "text": user["content"]},
        {"type": "image_url", "image_url": {"url": data_url}},
    ]
    parsed, result = await get_llm().complete_json(
        messages,
        model=s.vision_model,
        max_tokens=s.ocr_max_tokens,
        temperature=0.0,
        json_mode=True,
        reasoning_effort="none",
        obs=obs,
        name=name,
        prompt=bundle.langfuse_prompt,
        deadline=deadline,
    )
    text = str(parsed.get("text") or "").strip()
    description = str(parsed.get("description") or "").strip()
    return text, description, result
