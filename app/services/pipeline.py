"""Editorial pipeline.

Orchestrates the end-to-end flow: pick a story → research it → write the
article → save the draft (with research linkage, analytics, and optional
auto-generated image). Used both by Telegram handlers and by the
scheduler's automated runs.
"""

from __future__ import annotations

from app.database.models import Article, ArticleKind, ArticleStatus, NewsStory
from app.database.repositories import (
    AnalyticsRepository,
    ArticleRepository,
    CategoryRepository,
    ImageRepository,
    ResearchRepository,
    StoryRepository,
)
from app.logging_config import get_logger
from app.services.ai.editor import Editor
from app.services.ai.researcher import Researcher
from app.services.ai.social import SocialWriter
from app.services.ai.writer import GeneratedArticle, Writer
from app.services.images.base import ImageProvider

log = get_logger(__name__)


class NewsroomPipeline:
    def __init__(
        self,
        researcher: Researcher,
        writer: Writer,
        editor: Editor,
        social: SocialWriter,
        image_provider: ImageProvider,
        articles: ArticleRepository,
        research: ResearchRepository,
        stories: StoryRepository,
        categories: CategoryRepository,
        images: ImageRepository,
        analytics: AnalyticsRepository,
    ) -> None:
        self.researcher = researcher
        self.writer = writer
        self.editor = editor
        self.social = social
        self.image_provider = image_provider
        self.articles = articles
        self.research = research
        self.stories = stories
        self.categories = categories
        self.images = images
        self.analytics = analytics

    def _require_ai(self) -> None:
        """Fail fast with an operator-friendly message when AI is disabled."""
        if self.researcher is None or self.writer is None or self.editor is None:
            raise RuntimeError(
                "AI features are disabled — set ANTHROPIC_API_KEY and restart."
            )

    # ── Research ───────────────────────────────────────────────────────────

    async def research_topic(
        self, topic: str, context: str | None = None,
        story_id: int | None = None, chat_id: int | None = None,
    ):
        self._require_ai()
        result = await self.researcher.research(topic, context=context)
        report = await self.research.add(
            topic=topic,
            report_markdown=result.report_markdown,
            source_links=result.source_links,
            story_id=story_id,
            requested_by_chat_id=chat_id,
        )
        await self.analytics.record("research_completed", {"topic": topic})
        return report

    # ── Article generation ─────────────────────────────────────────────────

    async def generate_from_story(self, story: NewsStory) -> Article:
        category = await self.categories.get(story.category_id)
        category_name = category.name if category else None

        context = f"Headline: {story.title}\nURL: {story.url}"
        if story.summary:
            context += f"\nSummary: {story.summary}"

        report = await self.research_topic(story.title, context=context, story_id=story.id)
        generated = await self.writer.write_from_research(
            topic=story.title,
            research_markdown=report.report_markdown,
            category=category_name,
        )
        article = await self._save_draft(
            generated,
            kind=ArticleKind.NEWS,
            category=category_name,
            story_id=story.id,
            research_id=report.id,
        )
        await self.stories.mark_used(story.id)
        return article

    async def generate_from_topic(self, topic: str, category: str | None = None) -> Article:
        report = await self.research_topic(topic)
        generated = await self.writer.write_from_research(
            topic=topic, research_markdown=report.report_markdown, category=category
        )
        return await self._save_draft(
            generated, kind=ArticleKind.NEWS, category=category, research_id=report.id
        )

    async def generate_creative(self, brief: str) -> Article:
        self._require_ai()
        generated = await self.writer.write_creative(brief)
        return await self._save_draft(generated, kind=ArticleKind.CREATIVE, category=None)

    async def _save_draft(
        self,
        generated: GeneratedArticle,
        *,
        kind: ArticleKind,
        category: str | None,
        story_id: int | None = None,
        research_id: int | None = None,
    ) -> Article:
        article = await self.articles.add(
            kind=kind,
            status=ArticleStatus.DRAFT,
            title=generated.headline,
            subheadline=generated.subheadline,
            featured_quote=generated.featured_quote,
            body_markdown=generated.body_markdown,
            excerpt=generated.excerpt,
            category=category or (generated.suggested_categories[0] if generated.suggested_categories else None),
            suggested_categories=generated.suggested_categories,
            tags=generated.suggested_tags,
            seo_title=generated.seo_title,
            seo_description=generated.seo_description,
            meta_description=generated.meta_description,
            slug=generated.url_slug,
            word_count=generated.word_count,
            reading_time_minutes=generated.reading_time_minutes,
            story_id=story_id,
            research_id=research_id,
        )
        await self.analytics.record(
            "article_generated",
            {"article_id": article.id, "kind": kind.value, "words": article.word_count},
        )
        log.info("draft_saved", article_id=article.id, words=article.word_count)
        return article

    # ── Editing ────────────────────────────────────────────────────────────

    async def apply_edit(self, article: Article, instruction: str) -> Article:
        """Apply a natural-language edit, snapshotting the prior version."""
        self._require_ai()
        await self.articles.add_revision(
            article.id, article.title, article.body_markdown, instruction
        )
        revised = await self.editor.revise(
            instruction=instruction,
            title=article.title,
            subheadline=article.subheadline,
            featured_quote=article.featured_quote,
            body_markdown=article.body_markdown,
            excerpt=article.excerpt,
            seo_title=article.seo_title,
            seo_description=article.seo_description,
            meta_description=article.meta_description,
            url_slug=article.slug,
            tags=article.tags or [],
            categories=article.suggested_categories or [],
        )
        await self.articles.update_fields(
            article.id,
            title=revised.headline,
            subheadline=revised.subheadline,
            featured_quote=revised.featured_quote,
            body_markdown=revised.body_markdown,
            excerpt=revised.excerpt,
            suggested_categories=revised.suggested_categories,
            tags=revised.suggested_tags,
            seo_title=revised.seo_title,
            seo_description=revised.seo_description,
            meta_description=revised.meta_description,
            slug=revised.url_slug,
            word_count=revised.word_count,
            reading_time_minutes=revised.reading_time_minutes,
        )
        await self.analytics.record("article_edited", {"article_id": article.id})
        return await self.articles.get(article.id)

    # ── Images ─────────────────────────────────────────────────────────────

    async def generate_image(self, article: Article, mode: str):
        result = await self.image_provider.generate(
            title=article.title, mode=mode, category=article.category
        )
        image = await self.images.add(
            article_id=article.id,
            mode=mode,
            provider=result.provider,
            prompt=result.prompt,
            file_path=str(result.file_path),
        )
        await self.articles.update_fields(article.id, featured_image_id=image.id)
        await self.analytics.record("image_generated", {"article_id": article.id, "mode": mode})
        return image

    async def attach_uploaded_image(self, article: Article, file_path: str):
        image = await self.images.add(
            article_id=article.id,
            mode="upload",
            provider="user",
            prompt=None,
            file_path=file_path,
        )
        await self.articles.update_fields(article.id, featured_image_id=image.id)
        return image
