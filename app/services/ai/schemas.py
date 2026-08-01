"""JSON schemas for structured AI outputs."""

from __future__ import annotations

ARTICLE_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "subheadline": {"type": "string"},
        "featured_quote": {
            "type": "string",
            "description": "One striking pull-quote from the article.",
        },
        "body_markdown": {
            "type": "string",
            "description": (
                "Full article body in Markdown with ## section headings: "
                "introduction, background, main story, analysis, community "
                "perspective, conclusion. Do not repeat the headline."
            ),
        },
        "excerpt": {"type": "string"},
        "suggested_categories": {"type": "array", "items": {"type": "string"}},
        "suggested_tags": {"type": "array", "items": {"type": "string"}},
        "seo_title": {"type": "string"},
        "seo_description": {"type": "string"},
        "meta_description": {"type": "string"},
        "url_slug": {"type": "string"},
    },
    "required": [
        "headline",
        "subheadline",
        "featured_quote",
        "body_markdown",
        "excerpt",
        "suggested_categories",
        "suggested_tags",
        "seo_title",
        "seo_description",
        "meta_description",
        "url_slug",
    ],
    "additionalProperties": False,
}

SOCIAL_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "threads": {"type": "string"},
        "instagram": {"type": "string"},
        "facebook": {"type": "string"},
        "bluesky": {"type": "string"},
        "linkedin": {"type": "string"},
        "newsletter": {"type": "string"},
    },
    "required": ["threads", "instagram", "facebook", "bluesky", "linkedin", "newsletter"],
    "additionalProperties": False,
}
