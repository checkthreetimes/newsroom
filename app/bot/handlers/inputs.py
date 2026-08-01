"""Free-text input router.

Handlers that need a follow-up message set
``context.user_data["pending"] = {"action": ..., ...}``; this module
dispatches the next text message to the right place and clears the state.
"""

from __future__ import annotations

from datetime import datetime, timezone

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, tasks, views
from app.bot.auth import restricted
from app.bot.handlers import research as research_handlers
from app.bot.handlers import write as write_handlers
from app.bot.keyboards import SETTING_LABELS


@restricted
async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    had_pending = context.user_data.pop("pending", None) is not None
    await update.effective_message.reply_text(
        "Cancelled." if had_pending else "Nothing to cancel.",
        reply_markup=keyboards.main_menu(),
    )


@restricted
async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    pending = context.user_data.get("pending")
    text = (update.effective_message.text or "").strip()
    chat_id = update.effective_chat.id

    if not pending:
        await update.effective_message.reply_text(
            "Use the menu below, or a command like /research <topic> or "
            "/write <brief>.",
            reply_markup=keyboards.main_menu(),
        )
        return

    action = pending.get("action")
    context.user_data.pop("pending", None)
    container = context.bot_data["container"]

    if action == "research":
        await research_handlers.start_research(chat_id, text, context)

    elif action == "write":
        await write_handlers.start_write(chat_id, text, context)

    elif action == "edit":
        article = await container.article_repo.get(pending["article_id"])
        if article is None:
            await update.effective_message.reply_text("That draft no longer exists.")
            return
        await update.effective_message.reply_text(
            f"✏️ Applying to draft #{article.id}: “{text}”\nWorking…"
        )

        async def job() -> None:
            revised = await container.pipeline.apply_edit(article, text)
            await tasks.send_long(
                context.bot,
                chat_id,
                "✅ Edit applied.\n\n" + views.draft_card(revised),
                reply_markup=keyboards.draft_actions(revised),
            )

        tasks.spawn(job(), bot=context.bot, chat_id=chat_id, failure_prefix="Edit failed")

    elif action == "schedule_article":
        article = await container.article_repo.get(pending["article_id"])
        if article is None:
            await update.effective_message.reply_text("That draft no longer exists.")
            return
        when = _parse_datetime(text)
        if when is None:
            await update.effective_message.reply_text(
                "I couldn't read that time. Use YYYY-MM-DD HH:MM (UTC), e.g. "
                "2026-08-01 14:30. Press 📅 Schedule on the draft to retry."
            )
            return
        await update.effective_message.reply_text("📅 Scheduling…")

        async def sched_job() -> None:
            await container.publisher.schedule(article, when)
            fresh = await container.article_repo.get(article.id)
            await context.bot.send_message(
                chat_id,
                f"📅 Scheduled for {when:%Y-%m-%d %H:%M} UTC.\n\n"
                + views.draft_card(fresh),
                reply_markup=keyboards.draft_actions(fresh),
            )

        tasks.spawn(
            sched_job(), bot=context.bot, chat_id=chat_id, failure_prefix="Scheduling failed"
        )

    elif action == "schedule_slot":
        slot = pending["slot"]
        if not _valid_time(text):
            await update.effective_message.reply_text(
                "Please send a time as HH:MM in 24-hour format, e.g. 08:30."
            )
            return
        await container.settings_repo.set(f"schedule.{slot}", text)
        if container.scheduler is not None:
            await container.scheduler.reschedule_generation()
        await update.effective_message.reply_text(
            f"📅 {slot.capitalize()} slot set to {text} "
            f"({container.settings.timezone}).",
            reply_markup=keyboards.main_menu(),
        )

    elif action == "setting":
        key = pending["key"]
        await container.settings_repo.set(key, text)
        label = SETTING_LABELS.get(key, key)
        note = ""
        if key.startswith("editorial."):
            await _apply_editorial_setting(container, key, text)
        elif key == "images.provider":
            note = (
                "\nNote: provider changes take effect after a restart."
                if text not in ("placeholder", "stability")
                else ""
            )
        elif key == "wordpress.base_url":
            note = "\nNote: WordPress URL changes take effect after a restart."
        await update.effective_message.reply_text(
            f"⚙ {label} set to: {text}{note}", reply_markup=keyboards.main_menu()
        )

    else:
        await update.effective_message.reply_text(
            "I lost track of what that was for — please try again from the menu.",
            reply_markup=keyboards.main_menu(),
        )


async def _apply_editorial_setting(container, key: str, value: str) -> None:
    """Apply live editorial settings to the writer without a restart."""
    writer = container.pipeline.writer
    if writer is None:
        return
    if key == "editorial.min_words":
        try:
            writer.min_words = int(value)
        except ValueError:
            pass
    elif key == "editorial.max_words":
        try:
            writer.max_words = int(value)
        except ValueError:
            pass
    elif key == "editorial.style":
        writer.style = value
    elif key == "editorial.tone":
        writer.tone = value


def _parse_datetime(text: str) -> datetime | None:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _valid_time(text: str) -> bool:
    try:
        hour, minute = (int(p) for p in text.split(":"))
    except ValueError:
        return False
    return 0 <= hour <= 23 and 0 <= minute <= 59
