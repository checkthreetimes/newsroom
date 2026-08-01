"""Notification service.

Sends operational notifications (research complete, new drafts, publish
success/failure, connection problems, image failures) to the admin
Telegram chats. The bot instance is injected after the Telegram
application is built.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.logging_config import get_logger
from app.utils.text import chunk_text

if TYPE_CHECKING:
    from telegram import Bot

log = get_logger(__name__)


class Notifier:
    def __init__(self, admin_chat_ids: list[int]) -> None:
        self._chat_ids = admin_chat_ids
        self._bot: "Bot | None" = None

    def attach_bot(self, bot: "Bot") -> None:
        self._bot = bot

    async def send(self, text: str) -> None:
        if self._bot is None or not self._chat_ids:
            log.info("notification_skipped", text=text[:120])
            return
        for chat_id in self._chat_ids:
            try:
                for chunk in chunk_text(text):
                    await self._bot.send_message(chat_id=chat_id, text=chunk)
            except Exception as exc:  # noqa: BLE001 — notification failures are non-fatal
                log.warning("notification_failed", chat_id=chat_id, error=str(exc))

    # Convenience wrappers for the standard newsroom events -----------------

    async def research_complete(self, topic: str) -> None:
        await self.send(f"🔎 Research complete: {topic}")

    async def draft_ready(self, article_id: int, title: str, words: int) -> None:
        await self.send(f"📚 New draft #{article_id} ready ({words} words):\n{title}")

    async def published(self, title: str, url: str) -> None:
        await self.send(f"🚀 Published: {title}\n{url}")

    async def publish_failed(self, title: str, error: str) -> None:
        await self.send(f"❌ Publishing failed for “{title}”:\n{error}")

    async def wordpress_down(self, error: str) -> None:
        await self.send(f"⚠️ WordPress connection failed:\n{error}")

    async def image_failed(self, title: str, error: str) -> None:
        await self.send(f"🖼 Image generation failed for “{title}”:\n{error}")
