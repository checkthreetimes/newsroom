"""Application entrypoint.

Starts, in one asyncio process:

* the Telegram bot (long polling),
* the APScheduler automation jobs,
* the FastAPI status/control API (uvicorn).

Run with ``python -m app.main`` or via Docker.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path

import uvicorn
from telegram.ext import Application, ApplicationBuilder

from app.api.server import create_api
from app.bot.handlers import register_handlers
from app.config import Settings, get_settings
from app.container import Container, build_container
from app.database.engine import init_db
from app.logging_config import configure_logging, get_logger
from app.services.scheduler import NewsroomScheduler

log = get_logger(__name__)


def warn_if_storage_is_ephemeral(settings: Settings) -> None:
    """Warn when SQLite would live on a disk the platform wipes.

    Container platforms (Railway, Render, Fly, Heroku) reset the
    filesystem on every deploy unless a persistent volume is mounted. With
    SQLite on such a path, every draft, research report, and analytics row
    disappears on the next redeploy — silently. Detect the common case and
    say so loudly at startup.
    """
    if not settings.database_url.startswith("sqlite"):
        return
    on_paas = any(
        os.getenv(var)
        for var in ("RAILWAY_ENVIRONMENT", "RENDER", "FLY_APP_NAME", "DYNO")
    )
    if not on_paas:
        return

    db_path = Path(settings.database_url.split("///", 1)[-1]).resolve()
    mounts = os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "")
    persistent = any(
        str(db_path).startswith(str(Path(m).resolve()))
        for m in mounts.split(",")
        if m.strip()
    )
    if persistent:
        return

    log.warning(
        "ephemeral_database_storage",
        database=str(db_path),
        hint=(
            "This platform wipes the filesystem on redeploy, so all drafts "
            "and analytics will be lost. Mount a persistent volume covering "
            "this path, or switch DATABASE_URL to PostgreSQL."
        ),
    )


async def bootstrap(settings: Settings) -> Container:
    """Create the container, initialize the DB, and sync news sources."""
    warn_if_storage_is_ephemeral(settings)
    container = build_container(settings)
    await init_db(container.engine)
    try:
        await container.collector.sync_sources_from_config()
    except FileNotFoundError:
        log.warning("sources_file_missing", path=str(settings.sources_file))
    except Exception as exc:  # noqa: BLE001 — a bad config must not block startup
        log.error("sources_sync_failed", error=str(exc))
    return container


def build_bot(container: Container) -> Application:
    application = (
        ApplicationBuilder()
        .token(container.settings.telegram_bot_token)
        .concurrent_updates(True)
        .build()
    )
    application.bot_data["container"] = container
    register_handlers(application)
    return application


async def run() -> None:
    configure_logging()
    settings = get_settings()
    container = await bootstrap(settings)

    if not container.settings.admin_chat_ids:
        log.warning(
            "no_admin_chats_configured",
            hint="Set TELEGRAM_ADMIN_CHAT_IDS to restrict access.",
        )
    if container.ai is None:
        log.warning("ai_disabled", hint="Set ANTHROPIC_API_KEY to enable AI features.")
    if container.wordpress is None:
        log.warning("wordpress_disabled", hint="Set WORDPRESS_* to enable publishing.")

    application = build_bot(container)
    container.notifier.attach_bot(application.bot)

    scheduler = NewsroomScheduler(container)
    container.scheduler = scheduler

    api = create_api(container)
    api_config = uvicorn.Config(
        api,
        host=settings.api_host,
        port=settings.bind_port,
        log_level="warning",
        access_log=False,
    )
    api_server = uvicorn.Server(api_config)

    await application.initialize()
    await application.start()
    await application.updater.start_polling(drop_pending_updates=True)
    await scheduler.start()
    log.info(
        "newsroom_started",
        api=f"http://{settings.api_host}:{settings.bind_port}",
        model=settings.anthropic_model,
    )

    api_task = asyncio.create_task(api_server.serve())
    try:
        await api_task
    except asyncio.CancelledError:
        pass
    finally:
        log.info("newsroom_shutting_down")
        scheduler.shutdown()
        with contextlib.suppress(Exception):
            await application.updater.stop()
        with contextlib.suppress(Exception):
            await application.stop()
        with contextlib.suppress(Exception):
            await application.shutdown()
        await container.engine.dispose()


def main() -> None:
    try:
        asyncio.run(run())
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
