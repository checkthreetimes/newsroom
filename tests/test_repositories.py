"""Repository tests against an in-memory SQLite database."""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.models import ArticleStatus, Base
from app.database.repositories import (
    AnalyticsRepository,
    ArticleRepository,
    CategoryRepository,
    SettingsRepository,
    StoryRepository,
)


@pytest.fixture
async def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def test_category_upsert_is_idempotent(session_factory):
    repo = CategoryRepository(session_factory)
    first = await repo.upsert("hip-hop", "Hip-Hop", ["rap"])
    second = await repo.upsert("hip-hop", "Hip Hop", ["rap", "mixtape"])
    assert first.id == second.id
    assert second.name == "Hip Hop"
    assert len(await repo.list_all()) == 1


async def test_story_dedup_and_ranking(session_factory):
    categories = CategoryRepository(session_factory)
    stories = StoryRepository(session_factory)
    category = await categories.upsert("music", "Music", ["album"])

    assert not await stories.exists("hash-a")
    await stories.add(
        category_id=category.id, title="Low", url="https://a", dedup_hash="hash-a",
        relevance_score=1.0,
    )
    assert await stories.exists("hash-a")
    await stories.add(
        category_id=category.id, title="High", url="https://b", dedup_hash="hash-b",
        relevance_score=9.0,
    )

    top = await stories.top_unused(limit=2)
    assert [s.title for s in top] == ["High", "Low"]

    await stories.mark_used(top[0].id)
    remaining = await stories.top_unused(limit=2)
    assert [s.title for s in remaining] == ["Low"]


async def test_article_lifecycle_and_revisions(session_factory):
    repo = ArticleRepository(session_factory)
    article = await repo.add(
        title="Draft One", body_markdown="body", word_count=1600,
        reading_time_minutes=8, category="Music",
    )
    assert article.status == ArticleStatus.DRAFT

    await repo.add_revision(article.id, article.title, article.body_markdown, "tighten")
    await repo.update_fields(article.id, title="Draft One (edited)")
    updated = await repo.get(article.id)
    assert updated.title == "Draft One (edited)"

    await repo.update_fields(article.id, status=ArticleStatus.APPROVED)
    approved = await repo.list_by_status([ArticleStatus.APPROVED])
    assert len(approved) == 1
    assert await repo.count_by_status([ArticleStatus.APPROVED]) == 1


async def test_article_duplicate_creates_independent_draft(session_factory):
    repo = ArticleRepository(session_factory)
    original = await repo.add(
        title="Original", body_markdown="body", slug="original",
        status=ArticleStatus.PUBLISHED, tags=["a"],
    )
    copy = await repo.duplicate(original.id)
    assert copy.id != original.id
    assert copy.title == "Original (copy)"
    assert copy.slug == "original-copy"
    assert copy.status == ArticleStatus.DRAFT
    assert copy.tags == ["a"]


async def test_settings_repository_types(session_factory):
    repo = SettingsRepository(session_factory)
    assert await repo.get_bool("missing", True) is True
    await repo.set("automation.publish_approved", "true")
    assert await repo.get_bool("automation.publish_approved", False) is True
    await repo.set("automation.publish_approved", "false")
    assert await repo.get_bool("automation.publish_approved", True) is False

    await repo.set("editorial.min_words", "1800")
    assert await repo.get_int("editorial.min_words", 1500) == 1800
    await repo.set("editorial.min_words", "not-a-number")
    assert await repo.get_int("editorial.min_words", 1500) == 1500


async def test_analytics_summary(session_factory):
    articles = ArticleRepository(session_factory)
    analytics = AnalyticsRepository(session_factory)

    await articles.add(title="A", body_markdown="x", word_count=1600, category="Music")
    published = await articles.add(
        title="B", body_markdown="y", word_count=2000, category="Music"
    )
    await articles.update_fields(published.id, status=ArticleStatus.PUBLISHED)
    await analytics.record("article_generated", {"article_id": published.id})

    summary = await analytics.summary()
    assert summary["articles_generated"] == 2
    assert summary["articles_published"] == 1
    assert summary["average_word_count"] == 1800
    assert summary["top_categories"][0] == {"category": "Music", "count": 2}
    assert await analytics.count_events("article_generated") == 1
