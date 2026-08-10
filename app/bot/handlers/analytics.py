"""Analytics view."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, views
from app.bot.auth import restricted


async def _summary_with_automation(container) -> dict:
    """Analytics plus the current scheduled-generation state.

    Surfacing this alongside the counts makes ongoing API spend visible
    rather than something noticed on a bill.
    """
    summary = await container.analytics_repo.summary()
    summary["automation"] = await container.settings_repo.get_bool(
        "automation.generate_articles", container.settings.auto_generate_articles
    )
    return summary


async def show_analytics(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    summary = await _summary_with_automation(container)
    await query.edit_message_text(
        views.analytics_text(summary), reply_markup=keyboards.back_to_menu()
    )


@restricted
async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    summary = await _summary_with_automation(container)
    await update.effective_message.reply_text(
        views.analytics_text(summary), reply_markup=keyboards.main_menu()
    )
