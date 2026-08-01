"""Settings menu.

Values are read from the DB with environment defaults, and written back to
the DB so they survive restarts. Credential-shaped settings are never
echoed back to the chat.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards
from app.bot.auth import restricted
from app.bot.keyboards import SETTING_LABELS

BOOLEAN_KEYS = {
    "automation.publish_approved",
    "automation.generate_articles",
    "automation.collect_news",
    "automation.social_captions",
}


async def _values(container) -> dict[str, str]:
    s = container.settings
    stored = await container.settings_repo.all()
    defaults = {
        "editorial.min_words": str(s.article_min_words),
        "editorial.max_words": str(s.article_max_words),
        "editorial.style": s.writing_style,
        "editorial.tone": s.writing_tone,
        "automation.publish_approved": str(s.auto_publish_approved).lower(),
        "automation.generate_articles": str(s.auto_generate_articles).lower(),
        "automation.collect_news": str(s.auto_collect_news).lower(),
        "automation.social_captions": str(s.auto_social_captions).lower(),
        "images.provider": s.image_provider,
        "wordpress.base_url": s.wordpress_base_url or "(not set)",
    }
    return {key: stored.get(key, default) for key, default in defaults.items()}


async def show_settings(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    values = await _values(container)
    ai_state = "on" if container.ai else "off (ANTHROPIC_API_KEY missing)"
    wp_state = "configured" if container.wordpress else "not configured"
    await query.edit_message_text(
        "⚙ Settings\n\n"
        f"AI: {ai_state}\nWordPress: {wp_state}\n"
        f"Timezone: {container.settings.timezone}\n\n"
        "Tap a setting to change it. Credentials (Telegram token, API keys, "
        "WordPress password) are managed via environment variables only.",
        reply_markup=keyboards.settings_menu(values),
    )


@restricted
async def on_setting(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    container = context.bot_data["container"]
    key = query.data.split(":", 1)[1]

    if key == "test_wp":
        if container.wordpress is None:
            await query.edit_message_text(
                "🔌 WordPress is not configured. Set WORDPRESS_BASE_URL, "
                "WORDPRESS_USERNAME and WORDPRESS_APP_PASSWORD, then restart.",
                reply_markup=keyboards.back_to_menu(),
            )
            return
        ok = await container.wordpress.check_connection()
        if not ok:
            await container.notifier.wordpress_down("Connection test failed.")
        await query.edit_message_text(
            "🔌 WordPress connection OK." if ok else
            "❌ WordPress connection failed — check the URL, username, and "
            "application password.",
            reply_markup=keyboards.back_to_menu(),
        )
        return

    if key in BOOLEAN_KEYS:
        values = await _values(container)
        current = values.get(key, "false").lower() in {"1", "true", "yes", "on"}
        await container.settings_repo.set(key, "false" if current else "true")
        await show_settings(query, context)
        return

    if key not in SETTING_LABELS:
        await show_settings(query, context)
        return

    context.user_data["pending"] = {"action": "setting", "key": key}
    await query.edit_message_text(
        f"⚙ Send the new value for “{SETTING_LABELS[key]}”.\nUse /cancel to abort."
    )
