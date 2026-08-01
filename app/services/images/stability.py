"""Stability AI image provider.

Generates featured illustrations/infographic-style art via the Stability
AI REST API. Requires ``STABILITY_API_KEY`` and ``IMAGE_PROVIDER=stability``.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.logging_config import get_logger
from app.services.images.base import ImageProvider, ImageResult

log = get_logger(__name__)

API_URL = "https://api.stability.ai/v2beta/stable-image/generate/core"

_STYLE_PROMPTS = {
    "illustration": (
        "Editorial magazine cover illustration for an article titled '{title}'"
        "{category_part}. Bold contemporary art style, rich color, no text, "
        "no words, no lettering."
    ),
    "infographic": (
        "Clean modern abstract data-visualization art inspired by the topic "
        "'{title}'{category_part}. Geometric shapes, charts motifs, flat "
        "design, editorial quality, no text, no words."
    ),
}


class StabilityImageProvider(ImageProvider):
    name = "stability"

    def __init__(self, api_key: str, media_dir: Path) -> None:
        super().__init__(media_dir)
        self._api_key = api_key

    async def generate(self, *, title: str, mode: str, category: str | None = None) -> ImageResult:
        template = _STYLE_PROMPTS.get(mode, _STYLE_PROMPTS["illustration"])
        prompt = template.format(
            title=title,
            category_part=f" in the {category} section" if category else "",
        )
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                API_URL,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Accept": "image/*",
                },
                files={"none": (None, "")},
                data={"prompt": prompt, "aspect_ratio": "16:9", "output_format": "png"},
            )
            response.raise_for_status()

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        safe = re.sub(r"[^a-z0-9]+", "-", title.lower())[:40].strip("-") or "image"
        path = self.media_dir / f"{safe}-{mode}-{stamp}.png"
        path.write_bytes(response.content)
        log.info("stability_image_generated", path=str(path))
        return ImageResult(file_path=path, provider=self.name, prompt=prompt)
