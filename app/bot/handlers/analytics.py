"""Analytics view."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, views
from app.bot.auth import restricted


async def show_analytics(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    summary = await container.analytics_repo.summary()
    await query.edit_message_text(
        views.analytics_text(summary), reply_markup=keyboards.back_to_menu()
    )


@restricted
async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    summary = await container.analytics_repo.summary()
    await update.effective_message.reply_text(
        views.analytics_text(summary), reply_markup=keyboards.main_menu()
    )
