"""AI researcher.

Produces a structured editorial research report for a story or topic,
using Claude's server-side web search to consult multiple reputable
sources. The report and its source links are stored in the database for
editorial reference and article generation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.logging_config import get_logger
from app.services.ai.client import ClaudeClient

log = get_logger(__name__)

RESEARCH_SYSTEM = """\
You are the head researcher for Three Times Magazine, an Atlanta-based
culture magazine covering hip-hop, music, film, fashion, art, Black
culture, technology, and business.

Research the given topic using multiple reputable sources and produce a
detailed internal research report in Markdown with exactly these sections:

## Summary
## Timeline
## Background
## Key People
## Organizations
## Statistics
## Key Quotes
## Historical Context
## Community Reactions
## Sources

Rules:
- Verify facts across sources; note disagreements explicitly.
- Attribute every quote and statistic.
- In "Sources", list each source as a Markdown bullet with a full URL.
- Be thorough but factual — this report feeds a long-form article.
- If web search is unavailable, say so and rely on established knowledge,
  clearly marking anything that should be re-verified.
"""


@dataclass
class ResearchResult:
    topic: str
    report_markdown: str
    source_links: list[str]


class Researcher:
    def __init__(self, client: ClaudeClient, max_web_searches: int = 8) -> None:
        self._client = client
        self._max_web_searches = max_web_searches

    async def research(self, topic: str, context: str | None = None) -> ResearchResult:
        tools = None
        if self._max_web_searches > 0:
            tools = [
                {
                    "type": "web_search_20260209",
                    "name": "web_search",
                    "max_uses": self._max_web_searches,
                }
            ]
        prompt = f"Research this topic for an upcoming feature:\n\n{topic}"
        if context:
            prompt += f"\n\nAdditional context from our news desk:\n{context}"

        log.info("research_started", topic=topic)
        report = await self._client.complete_text(
            system=RESEARCH_SYSTEM, user=prompt, tools=tools, max_tokens=16000
        )
        links = _extract_links(report)
        log.info("research_finished", topic=topic, sources=len(links))
        return ResearchResult(topic=topic, report_markdown=report, source_links=links)


def _extract_links(markdown: str) -> list[str]:
    links = re.findall(r"https?://[^\s)\]>\"']+", markdown)
    seen: set[str] = set()
    unique: list[str] = []
    for link in links:
        link = link.rstrip(".,;")
        if link not in seen:
            seen.add(link)
            unique.append(link)
    return unique
