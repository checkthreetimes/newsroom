"""News collector.

Syncs categories/feeds from config/sources.yaml into the database, then
fetches every enabled feed, deduplicates entries, scores them for
relevance, and stores new stories.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from time import mktime

import feedparser
import yaml

from app.database.repositories import (
    CategoryRepository,
    SourceRepository,
    StoryRepository,
)
from app.logging_config import get_logger
from app.services.news.dedup import canonical_url, story_hash
from app.services.news.ranker import score_story

log = get_logger(__name__)


class NewsCollector:
    def __init__(
        self,
        categories: CategoryRepository,
        sources: SourceRepository,
        stories: StoryRepository,
        sources_file,
    ) -> None:
        self._categories = categories
        self._sources = sources
        self._stories = stories
        self._sources_file = sources_file

    async def sync_sources_from_config(self) -> None:
        """Load config/sources.yaml into the DB (idempotent)."""
        with open(self._sources_file, "r", encoding="utf-8") as fh:
            config = yaml.safe_load(fh) or {}
        keep_urls: set[str] = set()
        for entry in config.get("categories", []):
            category = await self._categories.upsert(
                slug=entry["slug"],
                name=entry["name"],
                keywords=entry.get("keywords", []),
            )
            for feed_url in entry.get("feeds", []):
                await self._sources.upsert(category.id, feed_url)
                keep_urls.add(feed_url)
        if keep_urls:
            await self._sources.disable_missing(keep_urls)
        log.info("sources_synced", feeds=len(keep_urls))

    async def collect(self) -> int:
        """Fetch all enabled feeds. Returns the number of new stories stored."""
        sources = await self._sources.list_enabled()
        category_cache = {c.id: c for c in await self._categories.list_all()}
        new_count = 0

        for source in sources:
            category = category_cache.get(source.category_id)
            if category is None or not category.enabled:
                continue
            try:
                # feedparser is synchronous — run it off the event loop.
                parsed = await asyncio.to_thread(feedparser.parse, source.url)
            except Exception as exc:  # noqa: BLE001 — a bad feed must not stop the run
                log.warning("feed_fetch_failed", url=source.url, error=str(exc))
                await self._sources.mark_fetched(source.id, error=str(exc))
                continue

            stored = 0
            for entry in parsed.entries[:25]:
                title = (entry.get("title") or "").strip()
                link = (entry.get("link") or "").strip()
                if not title or not link:
                    continue
                dedup = story_hash(title, link)
                if await self._stories.exists(dedup):
                    continue
                published_at = _entry_datetime(entry)
                summary = _clean_summary(entry.get("summary"))
                score = score_story(
                    title, summary, category.keywords or [], published_at
                )
                await self._stories.add(
                    category_id=category.id,
                    source_id=source.id,
                    title=title[:500],
                    url=canonical_url(link)[:1000],
                    summary=summary,
                    published_at=published_at,
                    dedup_hash=dedup,
                    relevance_score=score,
                )
                stored += 1
            new_count += stored
            await self._sources.mark_fetched(source.id, error=None)
            log.info("feed_collected", url=source.url, new_stories=stored)

        log.info("collection_finished", new_stories=new_count)
        return new_count


def _entry_datetime(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)
        if value:
            try:
                return datetime.fromtimestamp(mktime(value), tz=timezone.utc)
            except (ValueError, OverflowError):
                continue
    return None


def _clean_summary(summary: str | None) -> str | None:
    if not summary:
        return None
    import re

    text = re.sub(r"<[^>]+>", " ", summary)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:2000] or None
