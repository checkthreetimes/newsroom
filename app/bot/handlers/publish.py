"""Publish menu: articles ready to go out or recently published."""

from __future__ import annotations

from telegram.ext import ContextTypes

from app.bot import keyboards
from app.database.models import ArticleStatus


async def show_publish_menu(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    articles = await container.article_repo.list_by_status(
        [
            ArticleStatus.APPROVED,
            ArticleStatus.SCHEDULED,
            ArticleStatus.PUBLISH_FAILED,
            ArticleStatus.PUBLISHED,
        ],
        limit=10,
    )
    if not articles:
        await query.edit_message_text(
            "🚀 Nothing here yet. Approve a draft from 📚 Draft Queue and it "
            "will show up ready to publish.",
            reply_markup=keyboards.back_to_menu(),
        )
        return

    wp_note = (
        "" if container.wordpress else "\n⚠️ WordPress is not configured — "
        "set WORDPRESS_* env vars to enable publishing."
    )
    await query.edit_message_text(
        "🚀 Publishing — tap an article to publish, schedule, or review it:"
        + wp_note,
        reply_markup=keyboards.publish_list(articles),
    )
