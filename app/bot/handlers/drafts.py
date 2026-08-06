"""Draft queue: listing, viewing, and per-draft actions."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, tasks, views
from app.bot.auth import restricted
from app.database.models import ArticleStatus
from app.services import exporter
from app.utils.text import truncate

PAGE_SIZE = 8
ACTIVE_STATUSES = [
    ArticleStatus.DRAFT,
    ArticleStatus.APPROVED,
    ArticleStatus.SCHEDULED,
    ArticleStatus.PUBLISH_FAILED,
]

IMPROVE_INSTRUCTION = (
    "Polish this article for publication: tighten the prose, strengthen "
    "transitions, sharpen the headline and subheadline if needed, verify the "
    "structure flows, and improve SEO metadata. Keep length and facts intact."
)


@restricted
async def on_drafts_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    page = int(query.data.split(":")[1])
    container = context.bot_data["container"]

    articles = await container.article_repo.list_by_status(
        ACTIVE_STATUSES, limit=PAGE_SIZE + 1, offset=page * PAGE_SIZE
    )
    has_more = len(articles) > PAGE_SIZE
    articles = articles[:PAGE_SIZE]

    if not articles and page == 0:
        await query.edit_message_text(
            "📚 The draft queue is empty. Generate an article from 📰 "
            "Generate Articles or /write something.",
            reply_markup=keyboards.back_to_menu(),
        )
        return

    total = await container.article_repo.count_by_status(ACTIVE_STATUSES)
    await query.edit_message_text(
        f"📚 Draft Queue — {total} active article(s). Tap one to open it:",
        reply_markup=keyboards.drafts_list(articles, page, has_more),
    )


@restricted
async def on_draft_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    container = context.bot_data["container"]
    chat_id = update.effective_chat.id
    _, raw_id, action = query.data.split(":", 2)
    article = await container.article_repo.get(int(raw_id))
    if article is None or article.status == ArticleStatus.DELETED:
        await query.edit_message_text(
            "That draft no longer exists.", reply_markup=keyboards.back_to_menu()
        )
        return

    if action == "view":
        await query.edit_message_text(
            views.draft_card(article), reply_markup=keyboards.draft_actions(article)
        )

    elif action == "read":
        await tasks.send_long(
            context.bot,
            chat_id,
            views.full_article_text(article),
            reply_markup=keyboards.draft_actions(article),
        )

    elif action in ("edit", "rewrite"):
        context.user_data["pending"] = {"action": "edit", "article_id": article.id}
        hint = (
            "🔄 Describe how to rewrite this article (e.g. “rewrite the "
            "introduction”, “change the tone to investigative”)."
            if action == "rewrite"
            else "✏️ Send your editing instruction (e.g. “make it more "
            "conversational”, “reduce to 1700 words”, “add more statistics”)."
        )
        await query.edit_message_text(
            f"{hint}\n\nEditing draft #{article.id}: {article.title[:80]}\n"
            "Use /cancel to abort."
        )

    elif action == "improve":
        await query.edit_message_text(
            f"✨ Improving draft #{article.id} — one moment…"
        )

        async def improve_job() -> None:
            revised = await container.pipeline.apply_edit(article, IMPROVE_INSTRUCTION)
            await tasks.send_long(
                context.bot,
                chat_id,
                "✨ Improved!\n\n" + views.draft_card(revised),
                reply_markup=keyboards.draft_actions(revised),
            )

        tasks.spawn(
            improve_job(), bot=context.bot, chat_id=chat_id,
            failure_prefix="Improve failed",
        )

    elif action == "image":
        await query.edit_message_text(
            f"🖼 Featured image for draft #{article.id} — choose a mode:",
            reply_markup=keyboards.image_modes(article.id),
        )

    elif action == "social":
        await query.edit_message_text("📣 Generating social captions…")

        async def social_job() -> None:
            captions = await container.pipeline.social.generate(
                article.title, article.excerpt or "", None
            )
            await container.article_repo.update_fields(
                article.id, social_captions=captions
            )
            await tasks.send_long(
                context.bot,
                chat_id,
                f"📣 Social captions for #{article.id}\n\n"
                + views.social_captions_text(captions),
                reply_markup=keyboards.draft_actions(article),
            )

        tasks.spawn(
            social_job(), bot=context.bot, chat_id=chat_id,
            failure_prefix="Caption generation failed",
        )

    elif action == "approve":
        await container.article_repo.update_fields(
            article.id, status=ArticleStatus.APPROVED
        )
        article = await container.article_repo.get(article.id)
        await query.edit_message_text(
            "✅ Approved.\n\n" + views.draft_card(article),
            reply_markup=keyboards.draft_actions(article),
        )

    elif action == "delete":
        await query.edit_message_text(
            f"Delete draft #{article.id} — “{article.title[:60]}”?\n"
            "This also removes the WordPress draft if one exists.",
            reply_markup=keyboards.confirm_delete(article.id),
        )

    elif action == "confirmdelete":
        await container.publisher.delete(article)
        await query.edit_message_text(
            f"🗑 Draft #{article.id} deleted.", reply_markup=keyboards.back_to_menu()
        )

    elif action == "dup":
        copy = await container.article_repo.duplicate(article.id)
        await query.edit_message_text(
            f"📋 Duplicated as draft #{copy.id}.\n\n" + views.draft_card(copy),
            reply_markup=keyboards.draft_actions(copy),
        )

    elif action == "schedule":
        context.user_data["pending"] = {
            "action": "schedule_article",
            "article_id": article.id,
        }
        await query.edit_message_text(
            f"📅 When should draft #{article.id} publish?\n"
            "Send a UTC time as YYYY-MM-DD HH:MM (e.g. 2026-08-01 14:30).\n"
            "Use /cancel to abort."
        )

    elif action == "export":
        # Manual publishing path — works when the REST API is unreachable
        # (CDN/WAF block, WordPress down, or no WordPress configured).
        html = exporter.article_html_document(article)
        await context.bot.send_document(
            chat_id,
            document=html.encode("utf-8"),
            filename=f"{article.slug or 'article'}.html",
            caption=(
                f"📄 Draft #{article.id} — “{truncate(article.title, 60)}”\n\n"
                "Open it, select all, copy, and paste into the WordPress "
                "editor. Formatting, headings, and the pull-quote carry over."
            ),
        )
        await tasks.send_long(
            context.bot,
            chat_id,
            exporter.publishing_checklist(article),
            reply_markup=keyboards.draft_actions(article),
        )

    elif action == "wpdraft":
        await query.edit_message_text(
            f"📤 Sending draft #{article.id} to WordPress (as a draft, not "
            "published)…"
        )

        async def wpdraft_job() -> None:
            post_id = await container.publisher.push_draft(article)
            base = container.settings.wordpress_base_url.rstrip("/")
            fresh = await container.article_repo.get(article.id)
            await tasks.send_long(
                context.bot,
                chat_id,
                f"📤 Saved to WordPress as a draft (post ID {post_id}).\n"
                f"Edit it there: {base}/wp-admin/post.php?post={post_id}&action=edit\n\n"
                "It is NOT live — press 🚀 Publish here, or publish from "
                "WordPress when you're ready.\n\n" + views.draft_card(fresh),
                reply_markup=keyboards.draft_actions(fresh),
            )

        tasks.spawn(
            wpdraft_job(), bot=context.bot, chat_id=chat_id,
            failure_prefix="Sending to WordPress failed",
        )

    elif action == "publish":
        await query.edit_message_text(f"🚀 Publishing draft #{article.id}…")

        async def publish_job() -> None:
            try:
                url = await container.publisher.publish_now(article)
            except Exception:
                await container.article_repo.update_fields(
                    article.id, status=ArticleStatus.PUBLISH_FAILED
                )
                raise
            fresh = await container.article_repo.get(article.id)
            await container.notifier.published(fresh.title, url)
            text = f"🚀 Published!\n{url}"
            if fresh.social_captions:
                text += "\n\n📣 Social captions:\n\n" + views.social_captions_text(
                    fresh.social_captions
                )
            await tasks.send_long(
                context.bot, chat_id, text, reply_markup=keyboards.back_to_menu()
            )

        tasks.spawn(
            publish_job(), bot=context.bot, chat_id=chat_id,
            failure_prefix="Publishing failed",
        )
