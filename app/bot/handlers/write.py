"""Creative writing mode: /write <brief>."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, tasks, views
from app.bot.auth import restricted


@restricted
async def cmd_write(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    brief = " ".join(context.args or []).strip()
    if not brief:
        context.user_data["pending"] = {"action": "write"}
        await update.effective_message.reply_text(
            "✍️ What should I write? Examples:\n"
            "  /write horror story\n"
            "  /write short story about Atlanta\n"
            "  /write poetry\n"
            "  /write film review of the latest A24 release\n"
            "  /write opinion piece on AI journalism\n"
            "  /write investigative feature on Atlanta housing"
        )
        return
    await start_write(update.effective_chat.id, brief, context)


async def start_write(chat_id: int, brief: str, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    await context.bot.send_message(
        chat_id, f"✍️ Writing: “{brief}” — the draft will land in the Draft Queue."
    )

    async def job() -> None:
        article = await container.pipeline.generate_creative(brief)
        await tasks.send_long(
            context.bot,
            chat_id,
            "✍️ Creative draft ready!\n\n" + views.draft_card(article),
            reply_markup=keyboards.draft_actions(article),
        )

    tasks.spawn(job(), bot=context.bot, chat_id=chat_id, failure_prefix="Writing failed")
