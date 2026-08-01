"""Automation scheduler.

Runs the recurring newsroom jobs on APScheduler:

* news collection several times per day,
* automatic article generation at the configured morning / afternoon /
  evening slots (3 articles/day by default),
* a minutely check that publishes locally-scheduled articles that have
  come due, and auto-publishes approved articles when enabled.

Publication times are configurable at runtime from Telegram → 📅 Schedule;
the scheduler re-reads them from the settings table and reschedules jobs
on the fly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.database.models import ArticleStatus
from app.logging_config import get_logger

log = get_logger(__name__)

DEFAULT_SLOTS = {"morning": "08:00", "afternoon": "13:00", "evening": "18:30"}
COLLECT_HOURS = "6,10,14,18,22"  # five collection runs per day


class NewsroomScheduler:
    def __init__(self, container) -> None:
        self.c = container
        self.scheduler = AsyncIOScheduler(timezone=ZoneInfo(container.settings.timezone))

    async def start(self) -> None:
        await self._schedule_all()
        self.scheduler.start()
        log.info("scheduler_started")

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    async def _schedule_all(self) -> None:
        self.scheduler.add_job(
            self.collect_news,
            CronTrigger(hour=COLLECT_HOURS, minute=15),
            id="collect_news",
            replace_existing=True,
        )
        self.scheduler.add_job(
            self.publish_due,
            "interval",
            minutes=1,
            id="publish_due",
            replace_existing=True,
        )
        await self.reschedule_generation()

    async def reschedule_generation(self) -> None:
        """(Re)create the three daily generation jobs from stored settings."""
        for slot, default in DEFAULT_SLOTS.items():
            value = await self.c.settings_repo.get(f"schedule.{slot}", default) or default
            try:
                hour, minute = (int(p) for p in value.split(":"))
            except ValueError:
                hour, minute = (int(p) for p in default.split(":"))
            self.scheduler.add_job(
                self.generate_slot_article,
                CronTrigger(hour=hour, minute=minute),
                id=f"generate_{slot}",
                replace_existing=True,
                kwargs={"slot": slot},
            )
            log.info("generation_slot_scheduled", slot=slot, time=f"{hour:02d}:{minute:02d}")

    # ── Jobs ───────────────────────────────────────────────────────────────

    async def collect_news(self) -> None:
        enabled = await self.c.settings_repo.get_bool(
            "automation.collect_news", self.c.settings.auto_collect_news
        )
        if not enabled:
            return
        try:
            new = await self.c.collector.collect()
            log.info("scheduled_collection_done", new_stories=new)
        except Exception as exc:  # noqa: BLE001
            log.error("scheduled_collection_failed", error=str(exc))

    async def generate_slot_article(self, slot: str) -> None:
        enabled = await self.c.settings_repo.get_bool(
            "automation.generate_articles", self.c.settings.auto_generate_articles
        )
        if not enabled:
            return
        stories = await self.c.story_repo.top_unused(limit=1)
        if not stories:
            log.info("no_story_for_slot", slot=slot)
            return
        story = stories[0]
        try:
            article = await self.c.pipeline.generate_from_story(story)
        except Exception as exc:  # noqa: BLE001
            log.error("scheduled_generation_failed", slot=slot, error=str(exc))
            await self.c.notifier.send(f"❌ Automatic {slot} article failed:\n{exc}")
            return

        await self.c.notifier.draft_ready(article.id, article.title, article.word_count)

        # Optionally pre-generate the featured image for the draft.
        try:
            await self.c.pipeline.generate_image(article, mode="illustration")
        except Exception as exc:  # noqa: BLE001
            await self.c.notifier.image_failed(article.title, str(exc))

        # Auto-publish only when explicitly enabled.
        auto_publish = await self.c.settings_repo.get_bool(
            "automation.publish_approved", self.c.settings.auto_publish_approved
        )
        if auto_publish:
            fresh = await self.c.article_repo.get(article.id)
            try:
                url = await self.c.publisher.publish_now(fresh)
                await self.c.notifier.published(fresh.title, url)
            except Exception as exc:  # noqa: BLE001
                await self.c.article_repo.update_fields(
                    article.id, status=ArticleStatus.PUBLISH_FAILED
                )
                await self.c.notifier.publish_failed(fresh.title, str(exc))

    async def publish_due(self) -> None:
        """Publish articles whose local schedule time has arrived.

        WordPress ``status=future`` posts publish themselves server-side;
        this job covers articles scheduled while WordPress was unreachable
        and keeps local status in sync.
        """
        due = await self.c.article_repo.due_for_publication(datetime.now(timezone.utc))
        for article in due:
            try:
                url = await self.c.publisher.publish_now(article)
                await self.c.notifier.published(article.title, url)
            except Exception as exc:  # noqa: BLE001
                log.error("scheduled_publish_failed", article_id=article.id, error=str(exc))
                await self.c.article_repo.update_fields(
                    article.id, status=ArticleStatus.PUBLISH_FAILED
                )
                await self.c.notifier.publish_failed(article.title, str(exc))
