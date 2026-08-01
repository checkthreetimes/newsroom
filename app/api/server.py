"""FastAPI application.

A small read-mostly HTTP surface for health checks, analytics, and
triggering newsroom actions from outside Telegram (dashboards, cron,
webhooks). Telegram remains the primary interface.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.container import Container
from app.database.models import ArticleStatus


class ResearchRequest(BaseModel):
    topic: str


class GenerateRequest(BaseModel):
    topic: str
    category: str | None = None


def _article_dict(article) -> dict[str, Any]:
    return {
        "id": article.id,
        "title": article.title,
        "subheadline": article.subheadline,
        "status": article.status.value,
        "kind": article.kind.value,
        "category": article.category,
        "tags": article.tags,
        "word_count": article.word_count,
        "reading_time_minutes": article.reading_time_minutes,
        "slug": article.slug,
        "wordpress_post_id": article.wordpress_post_id,
        "scheduled_at": article.scheduled_at.isoformat() if article.scheduled_at else None,
        "published_at": article.published_at.isoformat() if article.published_at else None,
        "created_at": article.created_at.isoformat() if article.created_at else None,
    }


def create_api(container: Container) -> FastAPI:
    app = FastAPI(
        title="Three Times Magazine — AI Newsroom",
        version="1.0.0",
        description="Status and control API for the Telegram-operated newsroom.",
    )
    app.state.container = container

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "ai_enabled": container.ai is not None,
            "wordpress_configured": container.wordpress is not None,
            "scheduler_running": bool(
                container.scheduler and container.scheduler.scheduler.running
            ),
        }

    @app.get("/analytics")
    async def analytics() -> dict[str, Any]:
        return await container.analytics_repo.summary()

    @app.get("/articles")
    async def list_articles(status: str | None = None, limit: int = 20) -> list[dict]:
        if status:
            try:
                statuses = [ArticleStatus(status)]
            except ValueError as exc:
                raise HTTPException(400, f"Unknown status: {status}") from exc
        else:
            statuses = [s for s in ArticleStatus if s != ArticleStatus.DELETED]
        articles = await container.article_repo.list_by_status(statuses, limit=limit)
        return [_article_dict(a) for a in articles]

    @app.get("/articles/{article_id}")
    async def get_article(article_id: int) -> dict[str, Any]:
        article = await container.article_repo.get(article_id)
        if article is None:
            raise HTTPException(404, "Article not found")
        data = _article_dict(article)
        data["body_markdown"] = article.body_markdown
        data["excerpt"] = article.excerpt
        data["seo"] = {
            "seo_title": article.seo_title,
            "seo_description": article.seo_description,
            "meta_description": article.meta_description,
        }
        data["social_captions"] = article.social_captions
        return data

    @app.get("/stories")
    async def list_stories(limit: int = 20) -> list[dict]:
        stories = await container.story_repo.top_unused(limit=limit)
        return [
            {
                "id": s.id,
                "title": s.title,
                "url": s.url,
                "category_id": s.category_id,
                "relevance_score": s.relevance_score,
                "published_at": s.published_at.isoformat() if s.published_at else None,
            }
            for s in stories
        ]

    @app.get("/research")
    async def list_research(limit: int = 10) -> list[dict]:
        reports = await container.research_repo.recent(limit=limit)
        return [
            {
                "id": r.id,
                "topic": r.topic,
                "sources": r.source_links,
                "created_at": r.created_at.isoformat(),
            }
            for r in reports
        ]

    @app.post("/collect")
    async def collect() -> dict[str, int]:
        return {"new_stories": await container.collector.collect()}

    @app.post("/research")
    async def research(request: ResearchRequest) -> dict[str, Any]:
        report = await container.pipeline.research_topic(request.topic)
        return {"id": report.id, "topic": report.topic, "sources": report.source_links}

    @app.post("/articles/generate")
    async def generate(request: GenerateRequest) -> dict[str, Any]:
        article = await container.pipeline.generate_from_topic(
            request.topic, category=request.category
        )
        return _article_dict(article)

    @app.post("/articles/{article_id}/publish")
    async def publish(article_id: int) -> dict[str, Any]:
        article = await container.article_repo.get(article_id)
        if article is None:
            raise HTTPException(404, "Article not found")
        url = await container.publisher.publish_now(article)
        return {"id": article_id, "url": url}

    return app
