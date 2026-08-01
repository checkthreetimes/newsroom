"""Built-in image provider (no API key required).

Renders a branded editorial card with the article title on a
category-tinted background. Deterministic, fast, and always available —
useful as a default and as a fallback when an external provider fails.
"""

from __future__ import annotations

import hashlib
import re
import textwrap
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFont

from app.services.images.base import ImageProvider, ImageResult

WIDTH, HEIGHT = 1200, 675

_PALETTES = [
    ((24, 24, 32), (233, 84, 32)),    # charcoal / flame orange
    ((16, 36, 48), (240, 200, 80)),   # deep teal / gold
    ((40, 18, 44), (232, 106, 146)),  # plum / rose
    ((20, 40, 28), (150, 220, 120)),  # forest / mint
    ((30, 26, 60), (140, 160, 255)),  # indigo / periwinkle
]


class PlaceholderImageProvider(ImageProvider):
    name = "placeholder"

    async def generate(self, *, title: str, mode: str, category: str | None = None) -> ImageResult:
        seed = int(hashlib.sha256((category or title).encode()).hexdigest(), 16)
        background, accent = _PALETTES[seed % len(_PALETTES)]

        image = Image.new("RGB", (WIDTH, HEIGHT), background)
        draw = ImageDraw.Draw(image)

        # Accent band and simple grid motif for the "infographic" mode.
        draw.rectangle([0, HEIGHT - 14, WIDTH, HEIGHT], fill=accent)
        if mode == "infographic":
            for x in range(0, WIDTH, 120):
                draw.line([(x, 0), (x, HEIGHT)], fill=(*accent, 30), width=1)
            bar_heights = [(seed >> i) % 220 + 60 for i in range(0, 30, 5)]
            for i, bar in enumerate(bar_heights):
                x0 = 760 + i * 68
                draw.rectangle([x0, HEIGHT - 80 - bar, x0 + 44, HEIGHT - 80], fill=accent)

        font_title = _load_font(64)
        font_brand = _load_font(28)

        draw.text((60, 48), "THREE TIMES", font=font_brand, fill=accent)
        if category:
            draw.text((60, 90), category.upper(), font=font_brand, fill=(255, 255, 255))

        wrapped = textwrap.fill(title, width=28)[:400]
        draw.multiline_text(
            (60, 190), wrapped, font=font_title, fill=(255, 255, 255), spacing=14
        )

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        safe = re.sub(r"[^a-z0-9]+", "-", title.lower())[:40].strip("-") or "image"
        path = self.media_dir / f"{safe}-{mode}-{stamp}.png"
        image.save(path, "PNG")
        return ImageResult(file_path=path, provider=self.name, prompt=title)


def _load_font(size: int):
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()
