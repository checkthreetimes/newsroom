"""Publisher tests using a fake WordPress client."""

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.models import ArticleStatus, Base
from app.database.repositories import (
    AnalyticsRepository,
    ArticleRepository,
    ImageRepository,
)
from app.services.publisher import Publisher
from app.services.wordpress import WordPressError, seo_meta


class FakeWordPress:
    def __init__(self):
        self.posts: dict[int, dict] = {}
        self.uploaded: list[Path] = []
        self.next_id = 100

    async def create_post(self, **kwargs):
        post_id = self.next_id
        self.next_id += 1
        self.posts[post_id] = {"id": post_id, **kwargs, "link": f"https://mag.test/{post_id}"}
        return self.posts[post_id]

    async def update_post(self, post_id, **fields):
        self.posts[post_id].update(fields)
        return self.posts[post_id]

    async def publish_post(self, post_id):
        self.posts[post_id]["status"] = "publish"
        return self.posts[post_id]

    async def delete_post(self, post_id, force=False):
        self.posts.pop(post_id, None)

    async def upload_media(self, file_path, title=None):
        self.uploaded.append(Path(file_path))
        return {"id": 555}

    async def resolve_categories(self, names):
        return [1 for _ in names]

    async def resolve_tags(self, names):
        return [2 for _ in names]


@pytest.fixture
async def repos():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    yield (ArticleRepository(sf), ImageRepository(sf), AnalyticsRepository(sf))
    await engine.dispose()


def test_seo_meta_only_includes_present_fields():
    assert seo_meta(None, None, None) == {}
    assert seo_meta("Title", None, "Meta") == {
        "_yoast_wpseo_title": "Title",
        "_yoast_wpseo_metadesc": "Meta",
    }


def test_render_html_includes_subheadline_and_quote():
    class Stub:
        subheadline = "A sub"
        featured_quote = "A quote"
        body_markdown = "## Heading\n\nSome **bold** text."

    html = Publisher.render_html(Stub())
    assert "<em>A sub</em>" in html
    assert "<blockquote>" in html
    assert "<h2>Heading</h2>" in html
    assert "<strong>bold</strong>" in html


async def test_publish_now_updates_status_and_returns_url(repos):
    articles, images, analytics = repos
    wp = FakeWordPress()
    publisher = Publisher(wp, articles, images, analytics, social=None, auto_social=False)

    article = await articles.add(
        title="Story", body_markdown="Body", category="Music", tags=["atl"],
        slug="story", seo_title="Story SEO",
    )
    url = await publisher.publish_now(article)

    assert url.startswith("https://mag.test/")
    updated = await articles.get(article.id)
    assert updated.status == ArticleStatus.PUBLISHED
    assert updated.published_at is not None
    assert updated.wordpress_post_id in wp.posts
    assert await analytics.count_events("article_published") == 1


async def test_push_draft_reuses_existing_post(repos):
    articles, images, analytics = repos
    wp = FakeWordPress()
    publisher = Publisher(wp, articles, images, analytics, social=None, auto_social=False)

    article = await articles.add(title="Story", body_markdown="Body")
    first_id = await publisher.push_draft(article)
    refreshed = await articles.get(article.id)
    second_id = await publisher.push_draft(refreshed)

    assert first_id == second_id
    assert len(wp.posts) == 1


async def test_featured_image_is_uploaded_once(repos, tmp_path):
    articles, images, analytics = repos
    wp = FakeWordPress()
    publisher = Publisher(wp, articles, images, analytics, social=None, auto_social=False)

    image_path = tmp_path / "cover.png"
    image_path.write_bytes(b"fake-png")
    image = await images.add(
        mode="illustration", provider="placeholder", file_path=str(image_path)
    )
    article = await articles.add(
        title="Story", body_markdown="Body", featured_image_id=image.id
    )

    await publisher.push_draft(article)
    refreshed = await articles.get(article.id)
    await publisher.push_draft(refreshed)

    assert len(wp.uploaded) == 1
    assert (await images.get(image.id)).wordpress_media_id == 555


async def test_publishing_without_wordpress_raises(repos):
    articles, images, analytics = repos
    publisher = Publisher(None, articles, images, analytics, social=None, auto_social=False)
    article = await articles.add(title="Story", body_markdown="Body")

    with pytest.raises(WordPressError, match="not configured"):
        await publisher.publish_now(article)


async def test_delete_marks_article_deleted(repos):
    articles, images, analytics = repos
    wp = FakeWordPress()
    publisher = Publisher(wp, articles, images, analytics, social=None, auto_social=False)

    article = await articles.add(title="Story", body_markdown="Body")
    await publisher.push_draft(article)
    refreshed = await articles.get(article.id)
    await publisher.delete(refreshed)

    assert (await articles.get(article.id)).status == ArticleStatus.DELETED
    assert wp.posts == {}
