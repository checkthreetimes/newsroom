"""Featured image generation and upload."""

from __future__ import annotations

from pathlib import Path

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, tasks, views
from app.bot.auth import restricted


@restricted
async def on_image_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    container = context.bot_data["container"]
    chat_id = update.effective_chat.id
    _, raw_id, mode = query.data.split(":", 2)
    article = await container.article_repo.get(int(raw_id))
    if article is None:
        await query.edit_message_text(
            "That draft no longer exists.", reply_markup=keyboards.back_to_menu()
        )
        return

    if mode == "upload":
        context.user_data["pending"] = {
            "action": "upload_image",
            "article_id": article.id,
        }
        await query.edit_message_text(
            f"📤 Send the image for draft #{article.id} as a photo.\n"
            "Only upload images you own or are properly licensed to publish.\n"
            "Use /cancel to abort."
        )
        return

    await query.edit_message_text(f"🖼 Generating {mode} for draft #{article.id}…")

    async def job() -> None:
        try:
            image = await container.pipeline.generate_image(article, mode=mode)
        except Exception as exc:
            await container.notifier.image_failed(article.title, str(exc))
            raise
        fresh = await container.article_repo.get(article.id)
        with open(image.file_path, "rb") as fh:
            await context.bot.send_photo(
                chat_id, fh, caption=f"🖼 Featured image for #{fresh.id} ({mode})"
            )
        await context.bot.send_message(
            chat_id,
            views.draft_card(fresh),
            reply_markup=keyboards.draft_actions(fresh),
        )

    tasks.spawn(
        job(), bot=context.bot, chat_id=chat_id, failure_prefix="Image generation failed"
    )


@restricted
async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Attach a user-supplied photo as an article's featured image."""
    pending = context.user_data.get("pending")
    if not pending or pending.get("action") != "upload_image":
        await update.effective_message.reply_text(
            "Thanks — but I wasn't expecting an image. To attach one, open a "
            "draft → 🖼 Image → 📤 Upload my own."
        )
        return

    container = context.bot_data["container"]
    article = await container.article_repo.get(pending["article_id"])
    if article is None:
        context.user_data.pop("pending", None)
        await update.effective_message.reply_text("That draft no longer exists.")
        return

    photo = update.effective_message.photo[-1]  # highest resolution
    tg_file = await photo.get_file()
    media_dir = Path(container.settings.media_dir)
    media_dir.mkdir(parents=True, exist_ok=True)
    path = media_dir / f"upload-{article.id}-{photo.file_unique_id}.jpg"
    await tg_file.download_to_drive(custom_path=path)

    await container.pipeline.attach_uploaded_image(article, str(path))
    context.user_data.pop("pending", None)

    fresh = await container.article_repo.get(article.id)
    await update.effective_message.reply_text(
        f"✅ Image attached to draft #{fresh.id}.\n\n" + views.draft_card(fresh),
        reply_markup=keyboards.draft_actions(fresh),
    )
