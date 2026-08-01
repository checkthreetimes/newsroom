"""Publisher.

Pushes approved articles to WordPress: converts Markdown to HTML,
resolves categories/tags, uploads the featured image, writes SEO meta,
and handles publish-now, schedule, and delete. Also generates social
captions after a successful publish.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import markdown as md

from app.database.models import Article, ArticleStatus, utcnow
from app.database.repositories import AnalyticsRepository, ArticleRepository, ImageRepository
from app.logging_config import get_logger
from app.services.ai.social import SocialWriter
from app.services.wordpress import WordPressClient, WordPressError, seo_meta

log = get_logger(__name__)


class Publisher:
    def __init__(
        self,
        wordpress: WordPressClient | None,
        articles: ArticleRepository,
        images: ImageRepository,
        analytics: AnalyticsRepository,
        social: SocialWriter | None,
        auto_social: bool = True,
    ) -> None:
        self.wp = wordpress
        self.articles = articles
        self.images = images
        self.analytics = analytics
        self.social = social
        self.auto_social = auto_social

    def _require_wp(self) -> WordPressClient:
        if self.wp is None:
            raise WordPressError(
                "WordPress is not configured. Set WORDPRESS_BASE_URL, "
                "WORDPRESS_USERNAME and WORDPRESS_APP_PASSWORD."
            )
        return self.wp

    @staticmethod
    def render_html(article: Article) -> str:
        parts: list[str] = []
        if article.subheadline:
            parts.append(f"<p><em>{article.subheadline}</em></p>")
        if article.featured_quote:
            parts.append(f"<blockquote><p>{article.featured_quote}</p></blockquote>")
        parts.append(md.markdown(article.body_markdown, extensions=["extra"]))
        return "\n".join(parts)

    async def _featured_media_id(self, article: Article) -> int | None:
        if not article.featured_image_id:
            return None
        image = await self.images.get(article.featured_image_id)
        if image is None:
            return None
        if image.wordpress_media_id:
            return image.wordpress_media_id
        wp = self._require_wp()
        media = await wp.upload_media(Path(image.file_path), title=article.title)
        await self.images.set_wordpress_media_id(image.id, media["id"])
        return media["id"]

    async def push_draft(self, article: Article) -> int:
        """Create or update the WordPress draft for an article. Returns post ID."""
        wp = self._require_wp()
        html = self.render_html(article)
        category_ids = await wp.resolve_categories(
            [article.category] if article.category else (article.suggested_categories or [])[:2]
        )
        tag_ids = await wp.resolve_tags(article.tags or [])
        media_id = await self._featured_media_id(article)
        meta = seo_meta(article.seo_title, article.seo_description, article.meta_description)

        if article.wordpress_post_id:
            await wp.update_post(
                article.wordpress_post_id,
                title=article.title,
                content_html=html,
                excerpt=article.excerpt,
                slug=article.slug,
                category_ids=category_ids or None,
                tag_ids=tag_ids or None,
                featured_media_id=media_id,
                meta=meta or None,
            )
            return article.wordpress_post_id

        post = await wp.create_post(
            title=article.title,
            content_html=html,
            status="draft",
            excerpt=article.excerpt,
            slug=article.slug,
            category_ids=category_ids or None,
            tag_ids=tag_ids or None,
            featured_media_id=media_id,
            meta=meta or None,
        )
        await self.articles.update_fields(article.id, wordpress_post_id=post["id"])
        return post["id"]

    async def publish_now(self, article: Article) -> str:
        """Publish immediately. Returns the public URL."""
        wp = self._require_wp()
        post_id = await self.push_draft(article)
        post = await wp.publish_post(post_id)
        await self.articles.update_fields(
            article.id,
            status=ArticleStatus.PUBLISHED,
            published_at=utcnow(),
            wordpress_post_id=post_id,
        )
        await self.analytics.record("article_published", {"article_id": article.id})
        url = post.get("link", "")
        log.info("article_published", article_id=article.id, url=url)

        if self.auto_social and self.social is not None:
            try:
                captions = await self.social.generate(
                    article.title, article.excerpt or "", url
                )
                await self.articles.update_fields(article.id, social_captions=captions)
            except Exception as exc:  # noqa: BLE001 — captions must never block publishing
                log.warning("social_captions_failed", article_id=article.id, error=str(exc))
        return url

    async def schedule(self, article: Article, when: datetime) -> None:
        """Schedule publication in WordPress (status=future) and locally."""
        wp = self._require_wp()
        post_id = await self.push_draft(article)
        await wp.update_post(post_id, scheduled_at=when)
        await self.articles.update_fields(
            article.id, status=ArticleStatus.SCHEDULED, scheduled_at=when
        )
        await self.analytics.record(
            "article_scheduled", {"article_id": article.id, "when": when.isoformat()}
        )

    async def delete(self, article: Article, delete_remote: bool = True) -> None:
        if delete_remote and article.wordpress_post_id and self.wp is not None:
            try:
                await self.wp.delete_post(article.wordpress_post_id)
            except WordPressError as exc:
                log.warning("wp_delete_failed", article_id=article.id, error=str(exc))
        await self.articles.update_fields(article.id, status=ArticleStatus.DELETED)
        await self.analytics.record("article_deleted", {"article_id": article.id})
