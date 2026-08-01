"""Research commands: /research <topic> and the menu-driven flow."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, tasks
from app.bot.auth import restricted


@restricted
async def cmd_research(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    topic = " ".join(context.args or []).strip()
    if not topic:
        context.user_data["pending"] = {"action": "research"}
        await update.effective_message.reply_text(
            "🔎 What should I research? Send the topic as your next message."
        )
        return
    await start_research(update.effective_chat.id, topic, context)


async def start_research(chat_id: int, topic: str, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    await context.bot.send_message(
        chat_id,
        f"🔎 Researching “{topic}” across multiple sources — I'll send the "
        "report here when it's ready.",
    )

    async def job() -> None:
        report = await container.pipeline.research_topic(topic, chat_id=chat_id)
        await container.notifier.research_complete(topic)
        await tasks.send_long(
            context.bot,
            chat_id,
            f"🔎 Research report — {topic}\n\n{report.report_markdown}",
            reply_markup=keyboards.back_to_menu(),
        )

    tasks.spawn(job(), bot=context.bot, chat_id=chat_id, failure_prefix="Research failed")
