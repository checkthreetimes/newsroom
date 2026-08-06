"""Category management: enable/disable coverage areas."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards
from app.bot.auth import restricted

HEADER = (
    "📂 Categories\n\n"
    "Green categories are collected and eligible for automatic article "
    "generation. Tap to toggle.\n\n"
    "To manage the feeds inside a category:\n"
    "  /sources — list every feed and its status\n"
    "  /addfeed <category> <url> — add one\n"
    "  /removefeed <url> — disable one"
)


async def show_categories(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    cats = await container.category_repo.list_all()
    await query.edit_message_text(HEADER, reply_markup=keyboards.categories_menu(cats))


@restricted
async def on_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    container = context.bot_data["container"]
    _, raw_id, _action = query.data.split(":", 2)

    category = await container.category_repo.get(int(raw_id))
    if category is not None:
        await container.category_repo.set_enabled(category.id, not category.enabled)

    cats = await container.category_repo.list_all()
    await query.edit_message_text(HEADER, reply_markup=keyboards.categories_menu(cats))
