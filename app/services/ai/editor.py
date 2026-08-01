"""AI editor.

Applies natural-language editing instructions ("make it more
conversational", "reduce to 1700 words", "improve SEO", ...) to an
existing article and returns the revised article in the same structured
format the writer produces.
"""

from __future__ import annotations

from app.logging_config import get_logger
from app.services.ai.client import ClaudeClient
from app.services.ai.schemas import ARTICLE_SCHEMA
from app.services.ai.writer import GeneratedArticle

log = get_logger(__name__)

EDITOR_SYSTEM = """\
You are the managing editor of Three Times Magazine. You revise articles
according to editorial instructions while preserving factual accuracy,
attribution, and the magazine's voice.

Rules:
- Apply the instruction faithfully; leave everything else intact unless
  the instruction requires broader changes.
- Never invent facts, quotes, or statistics.
- Keep the Markdown ## section structure unless asked to change it.
- Update the SEO fields, excerpt, and pull-quote only when the edit makes
  them stale (or when the instruction targets them).
- Return the complete revised article, not a diff.
"""


class Editor:
    def __init__(self, client: ClaudeClient) -> None:
        self._client = client

    async def revise(
        self,
        *,
        instruction: str,
        title: str,
        subheadline: str | None,
        featured_quote: str | None,
        body_markdown: str,
        excerpt: str | None,
        seo_title: str | None,
        seo_description: str | None,
        meta_description: str | None,
        url_slug: str | None,
        tags: list[str],
        categories: list[str],
    ) -> GeneratedArticle:
        prompt = (
            f"Editorial instruction: {instruction}\n\n"
            "Current article:\n"
            f"HEADLINE: {title}\n"
            f"SUBHEADLINE: {subheadline or ''}\n"
            f"FEATURED QUOTE: {featured_quote or ''}\n"
            f"EXCERPT: {excerpt or ''}\n"
            f"SEO TITLE: {seo_title or ''}\n"
            f"SEO DESCRIPTION: {seo_description or ''}\n"
            f"META DESCRIPTION: {meta_description or ''}\n"
            f"URL SLUG: {url_slug or ''}\n"
            f"CATEGORIES: {', '.join(categories)}\n"
            f"TAGS: {', '.join(tags)}\n\n"
            f"BODY:\n{body_markdown}"
        )
        log.info("editor_started", instruction=instruction[:120])
        data = await self._client.complete_json(
            system=EDITOR_SYSTEM, user=prompt, output_schema=ARTICLE_SCHEMA,
            max_tokens=20000,
        )
        return GeneratedArticle.from_json(data)
