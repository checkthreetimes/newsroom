"""Helper for running long AI/publishing tasks without blocking the bot.

Generation and research can take minutes; handlers kick them off with
``spawn`` so the bot stays responsive, and the user gets a completion or
error message when the task finishes.
"""

from __future__ import annotations

import asyncio
from typing import Awaitable

from telegram import Bot

from app.logging_config import get_logger
from app.utils.text import chunk_text

log = get_logger(__name__)

_background_tasks: set[asyncio.Task] = set()


def spawn(coro: Awaitable, *, bot: Bot, chat_id: int, failure_prefix: str) -> None:
    """Run ``coro`` in the background; report failures to the chat."""

    async def runner() -> None:
        try:
            await coro
        except Exception as exc:  # noqa: BLE001 — surfaced to the operator
            log.error("background_task_failed", prefix=failure_prefix, error=str(exc))
            try:
                await bot.send_message(chat_id, f"❌ {failure_prefix}: {exc}")
            except Exception:  # noqa: BLE001
                pass

    task = asyncio.create_task(runner())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def send_long(bot: Bot, chat_id: int, text: str, reply_markup=None) -> None:
    """Send text of any length, chunked to Telegram's limit."""
    chunks = chunk_text(text)
    for i, chunk in enumerate(chunks):
        await bot.send_message(
            chat_id,
            chunk,
            reply_markup=reply_markup if i == len(chunks) - 1 else None,
        )
