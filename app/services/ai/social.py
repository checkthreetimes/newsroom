"""AI social-media caption generator.

After an article is published (or on demand), generates platform-tailored
copy for Threads, Instagram, Facebook, Bluesky, LinkedIn, and the
newsletter.
"""

from __future__ import annotations

from app.logging_config import get_logger
from app.services.ai.client import ClaudeClient
from app.services.ai.schemas import SOCIAL_SCHEMA

log = get_logger(__name__)

SOCIAL_SYSTEM = """\
You write social media copy for Three Times Magazine. For the given
article, produce platform-native copy:

- threads: conversational, ≤ 500 characters, 1-2 relevant hashtags.
- instagram: caption with a hook first line, short paragraphs, a call to
  read the full story ("link in bio"), 5-8 hashtags at the end.
- facebook: 2-3 sentences that invite discussion.
- bluesky: ≤ 300 characters, no hashtags, sharp and direct.
- linkedin: professional framing of why the story matters, 2-3 short
  paragraphs, no hashtags.
- newsletter: a 2-3 sentence summary blurb for the email digest.

Never fabricate details not present in the article. No emojis on
LinkedIn; sparing emoji use elsewhere.
"""


class SocialWriter:
    def __init__(self, client: ClaudeClient) -> None:
        self._client = client

    async def generate(self, title: str, excerpt: str, url: str | None) -> dict[str, str]:
        prompt = (
            f"Article headline: {title}\n"
            f"Excerpt: {excerpt}\n"
            f"URL: {url or '(not yet published)'}"
        )
        log.info("social_captions_started", title=title[:80])
        return await self._client.complete_json(
            system=SOCIAL_SYSTEM, user=prompt, output_schema=SOCIAL_SCHEMA,
            max_tokens=4000,
        )
