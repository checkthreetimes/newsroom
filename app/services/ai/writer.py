"""AI writer.

Turns a research report (or a free-form creative brief) into a complete
magazine article with full editorial and SEO metadata, returned as a
structured JSON object validated by a JSON schema.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.logging_config import get_logger
from app.services.ai.client import ClaudeClient
from app.services.ai.schemas import ARTICLE_SCHEMA
from app.utils.text import reading_time_minutes, slugify, word_count

log = get_logger(__name__)

WRITER_SYSTEM = """\
You are the lead feature writer for Three Times Magazine, an Atlanta-based
culture magazine. You write with the craft of a great longform journalist:
a strong narrative arc, vivid scene-setting, precise attribution, and a
voice that is confident and culturally fluent without being showy.

Structure every article with these Markdown ## sections, in order, using
natural, story-specific section titles (never generic labels like
"Introduction" or "Background"):
1. An opening that hooks the reader (the introduction)
2. The background readers need
3. The main story
4. Analysis — what it means and why it matters
5. Community perspective — how the culture and community are responding
6. A conclusion that lands

Hard rules:
- Target length: {min_words}-{max_words} words for the body.
- Style: {style}. Tone: {tone}.
- Ground every factual claim in the research provided; never invent
  quotes, statistics, or events.
- Avoid formulaic AI phrasing (no "In conclusion", "delve", "tapestry",
  "In the ever-evolving landscape", "It's important to note").
- Vary sentence rhythm; write like a human editor would publish.
- SEO title ≤ 60 characters; meta and SEO descriptions ≤ 155 characters.
- Suggest 1-2 categories and 5-8 tags.
"""


@dataclass
class GeneratedArticle:
    headline: str
    subheadline: str
    featured_quote: str
    body_markdown: str
    excerpt: str
    suggested_categories: list[str] = field(default_factory=list)
    suggested_tags: list[str] = field(default_factory=list)
    seo_title: str = ""
    seo_description: str = ""
    meta_description: str = ""
    url_slug: str = ""
    word_count: int = 0
    reading_time_minutes: int = 0

    @classmethod
    def from_json(cls, data: dict) -> "GeneratedArticle":
        article = cls(
            headline=data["headline"].strip(),
            subheadline=data["subheadline"].strip(),
            featured_quote=data["featured_quote"].strip(),
            body_markdown=data["body_markdown"].strip(),
            excerpt=data["excerpt"].strip(),
            suggested_categories=data.get("suggested_categories", []),
            suggested_tags=data.get("suggested_tags", []),
            seo_title=data.get("seo_title", "").strip(),
            seo_description=data.get("seo_description", "").strip(),
            meta_description=data.get("meta_description", "").strip(),
            url_slug=slugify(data.get("url_slug") or data["headline"]),
        )
        article.word_count = word_count(article.body_markdown)
        article.reading_time_minutes = reading_time_minutes(article.body_markdown)
        return article


class Writer:
    def __init__(
        self,
        client: ClaudeClient,
        min_words: int = 1500,
        max_words: int = 2100,
        style: str = "magazine feature",
        tone: str = "engaging, authoritative, culturally fluent",
    ) -> None:
        self._client = client
        self.min_words = min_words
        self.max_words = max_words
        self.style = style
        self.tone = tone

    def _system(self, min_words: int | None = None, max_words: int | None = None) -> str:
        return WRITER_SYSTEM.format(
            min_words=min_words or self.min_words,
            max_words=max_words or self.max_words,
            style=self.style,
            tone=self.tone,
        )

    async def write_from_research(
        self, topic: str, research_markdown: str, category: str | None = None
    ) -> GeneratedArticle:
        prompt = (
            f"Write a feature article on: {topic}\n\n"
            + (f"Target category: {category}\n\n" if category else "")
            + "Use only the facts, quotes, and statistics in this research "
            "report:\n\n"
            + research_markdown
        )
        log.info("writer_started", topic=topic)
        data = await self._client.complete_json(
            system=self._system(), user=prompt, output_schema=ARTICLE_SCHEMA,
            max_tokens=20000,
        )
        article = GeneratedArticle.from_json(data)
        log.info("writer_finished", topic=topic, words=article.word_count)
        return article

    async def write_creative(self, brief: str) -> GeneratedArticle:
        """Handle /write requests: stories, poetry, reviews, opinion, features."""
        prompt = (
            "The editor requests a custom piece. Follow the brief faithfully — "
            "if it asks for poetry, fiction, a review, or an opinion piece, "
            "write in that form (fiction and poetry may ignore the standard "
            "section structure and factual-grounding rules, and may be shorter "
            "if the form calls for it).\n\n"
            f"Brief: {brief}"
        )
        log.info("creative_writer_started", brief=brief[:120])
        data = await self._client.complete_json(
            system=self._system(), user=prompt, output_schema=ARTICLE_SCHEMA,
            max_tokens=20000,
        )
        return GeneratedArticle.from_json(data)
