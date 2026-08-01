"""Image provider interface.

Two AI modes are supported ("illustration" and "infographic"); a third
mode ("upload") stores a user-provided, properly licensed image. To add a
new AI backend, subclass :class:`ImageProvider` and register it in
``build_image_provider``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ImageResult:
    file_path: Path
    provider: str
    prompt: str


class ImageProvider(ABC):
    name: str = "base"

    def __init__(self, media_dir: Path) -> None:
        self.media_dir = Path(media_dir)
        self.media_dir.mkdir(parents=True, exist_ok=True)

    @abstractmethod
    async def generate(self, *, title: str, mode: str, category: str | None = None) -> ImageResult:
        """Generate a featured image for an article.

        ``mode`` is ``"illustration"`` or ``"infographic"``.
        """
