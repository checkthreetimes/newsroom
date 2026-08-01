"""Article generation from collected news stories."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, tasks, views
from app.bot.auth import restricted


async def show_generate_menu(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    cats = await container.category_repo.list_all(enabled_only=True)
    await query.edit_message_text(
        "📰 Generate an article — pick a category, or take the top-ranked "
        "story across all categories:",
        reply_markup=keyboards.generate_menu(cats),
    )


@restricted
async def on_generate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    container = context.bot_data["container"]
    chat_id = update.effective_chat.id
    parts = query.data.split(":")

    category_id: int | None = None
    if len(parts) == 3 and parts[1] == "c":
        category_id = int(parts[2])

    stories = await container.story_repo.top_unused(category_id=category_id, limit=1)
    if not stories:
        await query.edit_message_text(
            "No fresh unused stories found for that selection. Run /collect "
            "to fetch the feeds, or try another category.",
            reply_markup=keyboards.back_to_menu(),
        )
        return

    story = stories[0]
    await query.edit_message_text(
        f"⏳ Working on:\n“{story.title}”\n\n"
        "Researching sources and writing the article — this takes a few "
        "minutes. I'll message you when the draft is ready.",
        reply_markup=keyboards.back_to_menu(),
    )

    async def job() -> None:
        article = await container.pipeline.generate_from_story(story)
        await tasks.send_long(
            context.bot,
            chat_id,
            "📚 Draft ready!\n\n" + views.draft_card(article),
            reply_markup=keyboards.draft_actions(article),
        )

    tasks.spawn(
        job(), bot=context.bot, chat_id=chat_id, failure_prefix="Article generation failed"
    )


@restricted
async def cmd_collect(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    chat_id = update.effective_chat.id
    await update.effective_message.reply_text("📡 Collecting news from all feeds…")

    async def job() -> None:
        count = await container.collector.collect()
        await context.bot.send_message(
            chat_id, f"📡 Collection finished — {count} new stories stored."
        )

    tasks.spawn(
        job(), bot=context.bot, chat_id=chat_id, failure_prefix="News collection failed"
    )
