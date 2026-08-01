"""Authorization and audit logging for bot handlers."""

from __future__ import annotations

import functools
from typing import Awaitable, Callable

from telegram import Update
from telegram.ext import ContextTypes

from app.logging_config import get_logger

log = get_logger(__name__)

HandlerFunc = Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[None]]


def restricted(func: HandlerFunc) -> HandlerFunc:
    """Allow only configured admin chats; log every interaction."""

    @functools.wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        container = context.bot_data["container"]
        chat = update.effective_chat
        user = update.effective_user
        if chat is None:
            return
        allowed = container.settings.admin_chat_ids
        if allowed and chat.id not in allowed:
            log.warning("unauthorized_access", chat_id=chat.id)
            if update.effective_message:
                await update.effective_message.reply_text(
                    "⛔ This bot is private. Your chat ID "
                    f"({chat.id}) is not authorized."
                )
            return

        # Audit log (best-effort).
        try:
            if update.callback_query:
                await container.message_log.log(
                    chat.id, user.id if user else None, "callback",
                    update.callback_query.data or "",
                )
            elif update.effective_message and update.effective_message.text:
                kind = (
                    "command"
                    if update.effective_message.text.startswith("/")
                    else "text"
                )
                await container.message_log.log(
                    chat.id, user.id if user else None, kind,
                    update.effective_message.text,
                )
        except Exception as exc:  # noqa: BLE001
            log.warning("message_log_failed", error=str(exc))

        await func(update, context)

    return wrapper
