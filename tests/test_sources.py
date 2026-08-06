"""Feed-source management tests.

Covers the invariant that matters most for a container deploy: feeds added
at runtime from Telegram must survive the startup reconciliation against
config/sources.yaml, which would otherwise disable them on every restart.
"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.engine import init_db
from app.database.repositories import CategoryRepository, SourceRepository


@pytest.fixture
async def repos():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    await init_db(engine)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    yield CategoryRepository(sf), SourceRepository(sf)
    await engine.dispose()


async def test_config_feeds_default_to_config_managed(repos):
    categories, sources = repos
    category = await categories.upsert("music", "Music", [])
    source = await sources.upsert(category.id, "https://a.test/feed")
    assert source.from_config is True


async def test_runtime_feed_survives_config_sync(repos):
    """The regression this guards: a Telegram-added feed being wiped."""
    categories, sources = repos
    category = await categories.upsert("music", "Music", [])

    await sources.upsert(category.id, "https://from-yaml.test/feed")
    await sources.upsert(category.id, "https://added-in-chat.test/feed", from_config=False)

    # Simulate startup sync: only the YAML feed is in the file now.
    await sources.disable_missing({"https://from-yaml.test/feed"})

    enabled = {s.url for s in await sources.list_enabled()}
    assert "https://from-yaml.test/feed" in enabled
    assert "https://added-in-chat.test/feed" in enabled


async def test_config_feed_removed_from_yaml_is_disabled(repos):
    categories, sources = repos
    category = await categories.upsert("music", "Music", [])
    await sources.upsert(category.id, "https://stale.test/feed")
    await sources.upsert(category.id, "https://kept.test/feed")

    await sources.disable_missing({"https://kept.test/feed"})

    enabled = {s.url for s in await sources.list_enabled()}
    assert enabled == {"https://kept.test/feed"}


async def test_readding_a_runtime_feed_via_yaml_makes_it_config_managed(repos):
    categories, sources = repos
    category = await categories.upsert("music", "Music", [])
    await sources.upsert(category.id, "https://x.test/feed", from_config=False)

    promoted = await sources.upsert(category.id, "https://x.test/feed", from_config=True)
    assert promoted.from_config is True


async def test_runtime_upsert_does_not_demote_a_config_feed(repos):
    categories, sources = repos
    category = await categories.upsert("music", "Music", [])
    await sources.upsert(category.id, "https://x.test/feed", from_config=True)

    again = await sources.upsert(category.id, "https://x.test/feed", from_config=False)
    assert again.from_config is True


async def test_disable_and_lookup_by_url(repos):
    categories, sources = repos
    category = await categories.upsert("music", "Music", [])
    await sources.upsert(category.id, "https://a.test/feed")

    assert await sources.set_enabled_by_url("https://a.test/feed", False) is True
    assert await sources.list_enabled() == []
    assert (await sources.get_by_url("https://a.test/feed")).enabled is False

    # Unknown URL reports failure rather than silently succeeding.
    assert await sources.set_enabled_by_url("https://nope.test/feed", False) is False


async def test_list_all_includes_disabled(repos):
    categories, sources = repos
    category = await categories.upsert("music", "Music", [])
    await sources.upsert(category.id, "https://a.test/feed")
    await sources.upsert(category.id, "https://b.test/feed")
    await sources.set_enabled_by_url("https://b.test/feed", False)

    assert len(await sources.list_all()) == 2
    assert len(await sources.list_enabled()) == 1
