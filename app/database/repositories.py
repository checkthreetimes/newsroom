"""Repository layer.

Each repository wraps the SQLAlchemy session with intent-revealing methods
so services and bot handlers never build queries inline. All repositories
take an ``async_sessionmaker`` and open short-lived sessions per call,
which keeps them safe to share across asyncio tasks.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.models import (
    AnalyticsEvent,
    Article,
    ArticleStatus,
    Category,
    Image,
    NewsStory,
    ResearchReport,
    Revision,
    Setting,
    Source,
    TelegramMessageLog,
    utcnow,
)


class BaseRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory


class CategoryRepository(BaseRepository):
    async def upsert(self, slug: str, name: str, keywords: list[str]) -> Category:
        async with self._sf() as session:
            cat = (
                await session.execute(select(Category).where(Category.slug == slug))
            ).scalar_one_or_none()
            if cat is None:
                cat = Category(slug=slug, name=name, keywords=keywords)
                session.add(cat)
            else:
                cat.name = name
                cat.keywords = keywords
            await session.commit()
            await session.refresh(cat)
            return cat

    async def list_all(self, enabled_only: bool = False) -> Sequence[Category]:
        async with self._sf() as session:
            stmt = select(Category).order_by(Category.name)
            if enabled_only:
                stmt = stmt.where(Category.enabled.is_(True))
            return (await session.execute(stmt)).scalars().all()

    async def get(self, category_id: int) -> Category | None:
        async with self._sf() as session:
            return await session.get(Category, category_id)

    async def get_by_slug(self, slug: str) -> Category | None:
        async with self._sf() as session:
            return (
                await session.execute(select(Category).where(Category.slug == slug))
            ).scalar_one_or_none()

    async def set_enabled(self, category_id: int, enabled: bool) -> None:
        async with self._sf() as session:
            await session.execute(
                update(Category).where(Category.id == category_id).values(enabled=enabled)
            )
            await session.commit()

    async def set_wordpress_id(self, category_id: int, wp_id: int) -> None:
        async with self._sf() as session:
            await session.execute(
                update(Category)
                .where(Category.id == category_id)
                .values(wordpress_category_id=wp_id)
            )
            await session.commit()


class SourceRepository(BaseRepository):
    async def upsert(
        self, category_id: int, url: str, from_config: bool = True
    ) -> Source:
        async with self._sf() as session:
            src = (
                await session.execute(select(Source).where(Source.url == url))
            ).scalar_one_or_none()
            if src is None:
                src = Source(
                    category_id=category_id,
                    url=url,
                    enabled=True,
                    from_config=from_config,
                )
                session.add(src)
            else:
                src.category_id = category_id
                src.enabled = True
                # A feed that reappears in the config file becomes
                # config-managed again; a runtime feed stays runtime-owned.
                if from_config:
                    src.from_config = True
            await session.commit()
            await session.refresh(src)
            return src

    async def disable_missing(self, keep_urls: set[str]) -> None:
        """Disable config-managed feeds no longer present in sources.yaml.

        Feeds added at runtime from Telegram (``from_config=False``) are
        deliberately excluded — otherwise every restart would wipe them.
        """
        async with self._sf() as session:
            await session.execute(
                update(Source)
                .where(Source.url.not_in(keep_urls), Source.from_config.is_(True))
                .values(enabled=False)
            )
            await session.commit()

    async def list_enabled(self) -> Sequence[Source]:
        async with self._sf() as session:
            return (
                (await session.execute(select(Source).where(Source.enabled.is_(True))))
                .scalars()
                .all()
            )

    async def list_all(self) -> Sequence[Source]:
        async with self._sf() as session:
            return (
                (await session.execute(select(Source).order_by(Source.category_id, Source.url)))
                .scalars()
                .all()
            )

    async def get_by_url(self, url: str) -> Source | None:
        async with self._sf() as session:
            return (
                await session.execute(select(Source).where(Source.url == url))
            ).scalar_one_or_none()

    async def set_enabled_by_url(self, url: str, enabled: bool) -> bool:
        """Enable/disable one feed by URL. Returns False if it is unknown."""
        async with self._sf() as session:
            result = await session.execute(
                update(Source).where(Source.url == url).values(enabled=enabled)
            )
            await session.commit()
            return bool(result.rowcount)

    async def mark_fetched(self, source_id: int, error: str | None = None) -> None:
        async with self._sf() as session:
            await session.execute(
                update(Source)
                .where(Source.id == source_id)
                .values(last_fetched_at=utcnow(), last_error=error)
            )
            await session.commit()


class StoryRepository(BaseRepository):
    async def exists(self, dedup_hash: str) -> bool:
        async with self._sf() as session:
            return (
                await session.execute(
                    select(NewsStory.id).where(NewsStory.dedup_hash == dedup_hash)
                )
            ).scalar_one_or_none() is not None

    async def add(self, **fields: Any) -> NewsStory:
        async with self._sf() as session:
            story = NewsStory(**fields)
            session.add(story)
            await session.commit()
            await session.refresh(story)
            return story

    async def get(self, story_id: int) -> NewsStory | None:
        async with self._sf() as session:
            return await session.get(NewsStory, story_id)

    async def top_unused(
        self, category_id: int | None = None, limit: int = 5, max_age_hours: int = 72
    ) -> Sequence[NewsStory]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        async with self._sf() as session:
            stmt = (
                select(NewsStory)
                .where(
                    NewsStory.used_for_article.is_(False),
                    NewsStory.collected_at >= cutoff,
                )
                .order_by(NewsStory.relevance_score.desc())
                .limit(limit)
            )
            if category_id is not None:
                stmt = stmt.where(NewsStory.category_id == category_id)
            return (await session.execute(stmt)).scalars().all()

    async def mark_used(self, story_id: int) -> None:
        async with self._sf() as session:
            await session.execute(
                update(NewsStory).where(NewsStory.id == story_id).values(used_for_article=True)
            )
            await session.commit()


class ResearchRepository(BaseRepository):
    async def add(
        self,
        topic: str,
        report_markdown: str,
        source_links: list[str],
        story_id: int | None = None,
        requested_by_chat_id: int | None = None,
    ) -> ResearchReport:
        async with self._sf() as session:
            report = ResearchReport(
                topic=topic,
                report_markdown=report_markdown,
                source_links=source_links,
                story_id=story_id,
                requested_by_chat_id=requested_by_chat_id,
            )
            session.add(report)
            await session.commit()
            await session.refresh(report)
            return report

    async def get(self, report_id: int) -> ResearchReport | None:
        async with self._sf() as session:
            return await session.get(ResearchReport, report_id)

    async def recent(self, limit: int = 10) -> Sequence[ResearchReport]:
        async with self._sf() as session:
            return (
                (
                    await session.execute(
                        select(ResearchReport)
                        .order_by(ResearchReport.created_at.desc())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )


class ArticleRepository(BaseRepository):
    async def add(self, **fields: Any) -> Article:
        async with self._sf() as session:
            article = Article(**fields)
            session.add(article)
            await session.commit()
            await session.refresh(article)
            return article

    async def get(self, article_id: int) -> Article | None:
        async with self._sf() as session:
            return await session.get(Article, article_id)

    async def update_fields(self, article_id: int, **fields: Any) -> None:
        async with self._sf() as session:
            await session.execute(
                update(Article).where(Article.id == article_id).values(**fields)
            )
            await session.commit()

    async def list_by_status(
        self, statuses: list[ArticleStatus], limit: int = 10, offset: int = 0
    ) -> Sequence[Article]:
        async with self._sf() as session:
            stmt = (
                select(Article)
                .where(Article.status.in_(statuses))
                .order_by(Article.updated_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return (await session.execute(stmt)).scalars().all()

    async def count_by_status(self, statuses: list[ArticleStatus]) -> int:
        async with self._sf() as session:
            return (
                await session.execute(
                    select(func.count(Article.id)).where(Article.status.in_(statuses))
                )
            ).scalar_one()

    async def due_for_publication(self, now: datetime) -> Sequence[Article]:
        async with self._sf() as session:
            stmt = select(Article).where(
                Article.status == ArticleStatus.SCHEDULED,
                Article.scheduled_at.is_not(None),
                Article.scheduled_at <= now,
            )
            return (await session.execute(stmt)).scalars().all()

    async def add_revision(
        self, article_id: int, title: str, body_markdown: str, instruction: str | None
    ) -> None:
        async with self._sf() as session:
            session.add(
                Revision(
                    article_id=article_id,
                    title=title,
                    body_markdown=body_markdown,
                    instruction=instruction,
                )
            )
            await session.commit()

    async def duplicate(self, article_id: int) -> Article | None:
        async with self._sf() as session:
            original = await session.get(Article, article_id)
            if original is None:
                return None
            copy = Article(
                kind=original.kind,
                status=ArticleStatus.DRAFT,
                title=f"{original.title} (copy)",
                subheadline=original.subheadline,
                featured_quote=original.featured_quote,
                body_markdown=original.body_markdown,
                excerpt=original.excerpt,
                category=original.category,
                suggested_categories=original.suggested_categories,
                tags=original.tags,
                seo_title=original.seo_title,
                seo_description=original.seo_description,
                meta_description=original.meta_description,
                slug=f"{original.slug}-copy" if original.slug else None,
                word_count=original.word_count,
                reading_time_minutes=original.reading_time_minutes,
                story_id=original.story_id,
                research_id=original.research_id,
            )
            session.add(copy)
            await session.commit()
            await session.refresh(copy)
            return copy


class ImageRepository(BaseRepository):
    async def add(self, **fields: Any) -> Image:
        async with self._sf() as session:
            image = Image(**fields)
            session.add(image)
            await session.commit()
            await session.refresh(image)
            return image

    async def get(self, image_id: int) -> Image | None:
        async with self._sf() as session:
            return await session.get(Image, image_id)

    async def set_wordpress_media_id(self, image_id: int, media_id: int) -> None:
        async with self._sf() as session:
            await session.execute(
                update(Image).where(Image.id == image_id).values(wordpress_media_id=media_id)
            )
            await session.commit()


class MessageLogRepository(BaseRepository):
    async def log(self, chat_id: int, user_id: int | None, kind: str, content: str) -> None:
        async with self._sf() as session:
            session.add(
                TelegramMessageLog(
                    chat_id=chat_id, user_id=user_id, kind=kind, content=content[:4000]
                )
            )
            await session.commit()


class AnalyticsRepository(BaseRepository):
    async def record(self, event: str, payload: dict | None = None) -> None:
        async with self._sf() as session:
            session.add(AnalyticsEvent(event=event, payload=payload or {}))
            await session.commit()

    async def count_events(self, event: str, since: datetime | None = None) -> int:
        async with self._sf() as session:
            stmt = select(func.count(AnalyticsEvent.id)).where(AnalyticsEvent.event == event)
            if since is not None:
                stmt = stmt.where(AnalyticsEvent.created_at >= since)
            return (await session.execute(stmt)).scalar_one()

    async def summary(self) -> dict[str, Any]:
        """Aggregate analytics used by the bot and the API."""
        async with self._sf() as session:
            generated = (
                await session.execute(
                    select(func.count(Article.id)).where(
                        Article.status != ArticleStatus.DELETED
                    )
                )
            ).scalar_one()
            published = (
                await session.execute(
                    select(func.count(Article.id)).where(
                        Article.status == ArticleStatus.PUBLISHED
                    )
                )
            ).scalar_one()
            avg_words = (
                await session.execute(
                    select(func.avg(Article.word_count)).where(Article.word_count > 0)
                )
            ).scalar_one()
            by_category = (
                await session.execute(
                    select(Article.category, func.count(Article.id))
                    .where(Article.category.is_not(None))
                    .group_by(Article.category)
                    .order_by(func.count(Article.id).desc())
                    .limit(8)
                )
            ).all()
            week_ago = datetime.now(timezone.utc) - timedelta(days=7)
            published_this_week = (
                await session.execute(
                    select(func.count(Article.id)).where(
                        Article.status == ArticleStatus.PUBLISHED,
                        Article.published_at >= week_ago,
                    )
                )
            ).scalar_one()
            research_count = (
                await session.execute(select(func.count(ResearchReport.id)))
            ).scalar_one()
            top_topics = (
                await session.execute(
                    select(ResearchReport.topic, func.count(ResearchReport.id))
                    .group_by(ResearchReport.topic)
                    .order_by(func.count(ResearchReport.id).desc())
                    .limit(5)
                )
            ).all()
            return {
                "articles_generated": generated,
                "articles_published": published,
                "average_word_count": round(avg_words or 0),
                "top_categories": [{"category": c, "count": n} for c, n in by_category],
                "published_last_7_days": published_this_week,
                "research_reports": research_count,
                "most_requested_topics": [{"topic": t, "count": n} for t, n in top_topics],
            }


class SettingsRepository(BaseRepository):
    """DB-backed runtime settings with environment fallbacks."""

    async def get(self, key: str, default: str | None = None) -> str | None:
        async with self._sf() as session:
            row = await session.get(Setting, key)
            return row.value if row else default

    async def set(self, key: str, value: str) -> None:
        async with self._sf() as session:
            row = await session.get(Setting, key)
            if row is None:
                session.add(Setting(key=key, value=value))
            else:
                row.value = value
            await session.commit()

    async def get_bool(self, key: str, default: bool) -> bool:
        value = await self.get(key)
        if value is None:
            return default
        return value.strip().lower() in {"1", "true", "yes", "on"}

    async def get_int(self, key: str, default: int) -> int:
        value = await self.get(key)
        try:
            return int(value) if value is not None else default
        except ValueError:
            return default

    async def all(self) -> dict[str, str]:
        async with self._sf() as session:
            rows = (await session.execute(select(Setting))).scalars().all()
            return {r.key: r.value for r in rows}
