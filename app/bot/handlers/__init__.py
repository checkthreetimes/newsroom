"""Bot handler registration."""

from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    filters,
)

from app.bot.handlers import (
    analytics,
    categories,
    drafts,
    generate,
    images,
    inputs,
    menu,
    research,
    schedule,
    settings,
    sources,
    write,
)


def register_handlers(application: Application) -> None:
    # Commands
    application.add_handler(CommandHandler(["start", "menu"], menu.cmd_start))
    application.add_handler(CommandHandler("help", menu.cmd_help))
    application.add_handler(CommandHandler("research", research.cmd_research))
    application.add_handler(CommandHandler("write", write.cmd_write))
    application.add_handler(CommandHandler("collect", generate.cmd_collect))
    application.add_handler(CommandHandler("stats", analytics.cmd_stats))
    application.add_handler(CommandHandler("cancel", inputs.cmd_cancel))
    application.add_handler(CommandHandler("pause", schedule.cmd_pause))
    application.add_handler(CommandHandler("resume", schedule.cmd_resume))
    application.add_handler(CommandHandler("sources", sources.cmd_sources))
    application.add_handler(CommandHandler("addfeed", sources.cmd_addfeed))
    application.add_handler(CommandHandler("removefeed", sources.cmd_removefeed))

    # Callback queries, by namespace
    application.add_handler(CallbackQueryHandler(menu.on_menu, pattern=r"^menu:"))
    application.add_handler(CallbackQueryHandler(generate.on_generate, pattern=r"^gen:"))
    application.add_handler(CallbackQueryHandler(drafts.on_drafts_list, pattern=r"^drafts:"))
    application.add_handler(CallbackQueryHandler(drafts.on_draft_action, pattern=r"^d:"))
    application.add_handler(CallbackQueryHandler(images.on_image_action, pattern=r"^img:"))
    application.add_handler(CallbackQueryHandler(schedule.on_schedule, pattern=r"^sch:"))
    application.add_handler(CallbackQueryHandler(categories.on_category, pattern=r"^cat:"))
    application.add_handler(CallbackQueryHandler(settings.on_setting, pattern=r"^set:"))

    # Free-text input (edit instructions, topics, times, setting values)
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, inputs.on_text)
    )
    # Photo upload for user-provided featured images
    application.add_handler(MessageHandler(filters.PHOTO, images.on_photo))
