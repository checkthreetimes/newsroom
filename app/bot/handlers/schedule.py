"""Publishing schedule and automation toggles."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards
from app.bot.auth import restricted
from app.services.scheduler import DEFAULT_SLOTS


async def _current_state(container) -> tuple[dict[str, str], dict[str, bool]]:
    slots = {
        slot: (await container.settings_repo.get(f"schedule.{slot}", default) or default)
        for slot, default in DEFAULT_SLOTS.items()
    }
    automation = {
        "generate": await container.settings_repo.get_bool(
            "automation.generate_articles", container.settings.auto_generate_articles
        ),
        "collect": await container.settings_repo.get_bool(
            "automation.collect_news", container.settings.auto_collect_news
        ),
        "publish": await container.settings_repo.get_bool(
            "automation.publish_approved", container.settings.auto_publish_approved
        ),
    }
    return slots, automation


async def show_schedule_menu(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    slots, automation = await _current_state(container)
    await query.edit_message_text(
        "📅 Publishing Schedule\n\n"
        f"Three articles are generated per day ({container.settings.timezone}). "
        "Tap a slot to change its time, or toggle automation:",
        reply_markup=keyboards.schedule_menu(slots, automation),
    )


@restricted
async def cmd_pause(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Stop all automation immediately — the spend kill switch.

    Takes effect on the next scheduled tick without a redeploy, since the
    jobs read these flags from the database each run.
    """
    container = context.bot_data["container"]
    for key in (
        "automation.generate_articles",
        "automation.collect_news",
        "automation.publish_approved",
    ):
        await container.settings_repo.set(key, "false")
    await update.effective_message.reply_text(
        "⏸ All automation paused.\n\n"
        "No scheduled article generation, news collection, or auto-"
        "publishing will run. Nothing is deleted, and everything on demand "
        "(📰 Generate, /research, /write, /collect) still works.\n\n"
        "Resume with /resume, or turn items back on individually in "
        "📅 Schedule.",
        reply_markup=keyboards.main_menu(),
    )


@restricted
async def cmd_resume(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Re-enable scheduled collection and generation (not auto-publish)."""
    container = context.bot_data["container"]
    await container.settings_repo.set("automation.collect_news", "true")
    await container.settings_repo.set("automation.generate_articles", "true")
    slots, automation = await _current_state(container)
    times = ", ".join(f"{slot} {time}" for slot, time in slots.items())
    await update.effective_message.reply_text(
        "▶️ Automation resumed.\n\n"
        f"Three articles per day at: {times} ({container.settings.timezone}).\n"
        "Auto-publishing stays OFF — drafts wait for your review.\n\n"
        "Pause again any time with /pause.",
        reply_markup=keyboards.main_menu(),
    )


@restricted
async def on_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    container = context.bot_data["container"]
    _, kind, value = query.data.split(":", 2)

    if kind == "slot":
        context.user_data["pending"] = {"action": "schedule_slot", "slot": value}
        await query.edit_message_text(
            f"📅 New time for the {value} slot — send it as HH:MM "
            f"({container.settings.timezone}), e.g. 08:30.\nUse /cancel to abort."
        )
        return

    if kind == "auto":
        key = {
            "generate": "automation.generate_articles",
            "collect": "automation.collect_news",
            "publish": "automation.publish_approved",
        }[value]
        default = {
            "generate": container.settings.auto_generate_articles,
            "collect": container.settings.auto_collect_news,
            "publish": container.settings.auto_publish_approved,
        }[value]
        current = await container.settings_repo.get_bool(key, default)
        await container.settings_repo.set(key, "false" if current else "true")
        slots, automation = await _current_state(container)
        await query.edit_message_text(
            "📅 Publishing Schedule\n\n"
            f"Three articles are generated per day ({container.settings.timezone}). "
            "Tap a slot to change its time, or toggle automation:",
            reply_markup=keyboards.schedule_menu(slots, automation),
        )
