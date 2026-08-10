"""Main menu and navigation."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards
from app.bot.auth import restricted
from app.bot.handlers import (
    analytics as analytics_handlers,
    categories as category_handlers,
    generate as generate_handlers,
    publish as publish_handlers,
    schedule as schedule_handlers,
    settings as settings_handlers,
)

WELCOME = (
    "🗞 Three Times Magazine — AI Newsroom\n\n"
    "Generate, research, edit, illustrate, and publish articles — all from "
    "this chat.\n\n"
    "Quick commands:\n"
    "  /research <topic> — research anything\n"
    "  /write <brief> — custom piece (story, poetry, review, op-ed…)\n"
    "  /collect — fetch the news feeds now\n"
    "  /sources — list feeds  ·  /addfeed  ·  /removefeed\n"
    "  /stats — analytics\n"
    "  /pause — stop all automation (and API spend)  ·  /resume\n"
    "  /cancel — cancel a pending input"
)

HELP = (
    WELCOME
    + "\n\nWorkflow:\n"
    "1. 📰 Generate Articles → pick a category (or top story). The bot "
    "researches the story, writes a 1500–2100-word draft, and saves it to "
    "the Draft Queue.\n"
    "2. 📚 Draft Queue → open a draft to read, edit with natural language, "
    "generate a featured image, approve, schedule, or publish.\n"
    "3. 🚀 Publishing pushes to WordPress with categories, tags, SEO "
    "metadata, and the featured image; social captions are generated "
    "automatically.\n"
    "4. 📅 Schedule sets the three daily auto-generation slots and "
    "automation toggles.\n\n"
    "Where do drafts live?\n"
    "Drafts stay HERE (📚 Draft Queue) until you send them onward — nothing "
    "reaches WordPress automatically. Use:\n"
    "  📤 To WordPress — save it there as a draft to finish in the WP editor\n"
    "  🚀 Publish — put it live now\n"
    "  📅 Schedule — publish it at a set time\n\n"
    "Feeds\n"
    "/sources lists every feed and whether it's working. Add your own with "
    "/addfeed <category> <url> — the feed is checked before it's saved."
)


@restricted
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        WELCOME, reply_markup=keyboards.main_menu()
    )


@restricted
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP, reply_markup=keyboards.main_menu())


@restricted
async def on_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    section = query.data.split(":", 1)[1]

    if section == "main":
        await query.edit_message_text("🗞 Main Menu", reply_markup=keyboards.main_menu())
    elif section == "generate":
        await generate_handlers.show_generate_menu(query, context)
    elif section == "research":
        context.user_data["pending"] = {"action": "research"}
        await query.edit_message_text(
            "🔎 Send me the topic to research (or use /research <topic>).\n"
            "Example: Atlanta housing, Kendrick Lamar, AI journalism.",
            reply_markup=keyboards.back_to_menu(),
        )
    elif section == "editinfo":
        await query.edit_message_text(
            "📝 To edit a draft: open 📚 Draft Queue, pick the draft, then "
            "press ✏️ Edit and type an instruction like:\n\n"
            "  • Make the article more conversational\n"
            "  • Reduce to 1700 words\n"
            "  • Expand the history section\n"
            "  • Improve SEO\n"
            "  • Rewrite the introduction\n"
            "  • Focus more on Atlanta\n"
            "  • Change the tone to investigative\n"
            "  • Add more statistics",
            reply_markup=keyboards.back_to_menu(),
        )
    elif section == "images":
        await query.edit_message_text(
            "🖼 Images are generated per draft: open 📚 Draft Queue → pick a "
            "draft → 🖼 Image, then choose Illustration, Infographic, or "
            "upload your own licensed image.",
            reply_markup=keyboards.back_to_menu(),
        )
    elif section == "publish":
        await publish_handlers.show_publish_menu(query, context)
    elif section == "schedule":
        await schedule_handlers.show_schedule_menu(query, context)
    elif section == "categories":
        await category_handlers.show_categories(query, context)
    elif section == "analytics":
        await analytics_handlers.show_analytics(query, context)
    elif section == "settings":
        await settings_handlers.show_settings(query, context)
