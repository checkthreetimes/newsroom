"""Relevance ranking for collected stories.

Score = keyword relevance (matches against the category's keyword list,
title matches weighted higher than summary matches) + a recency bonus
that decays over 48 hours. Scores are comparable within a category.
"""

from __future__ import annotations

from datetime import datetime, timezone


def score_story(
    title: str,
    summary: str | None,
    keywords: list[str],
    published_at: datetime | None,
    now: datetime | None = None,
) -> float:
    now = now or datetime.now(timezone.utc)
    title_l = title.lower()
    summary_l = (summary or "").lower()

    keyword_score = 0.0
    for keyword in keywords:
        kw = keyword.lower()
        if kw in title_l:
            keyword_score += 2.0
        elif kw in summary_l:
            keyword_score += 1.0

    recency_score = 0.0
    if published_at is not None:
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        age_hours = max(0.0, (now - published_at).total_seconds() / 3600)
        recency_score = max(0.0, 3.0 * (1 - age_hours / 48))

    return round(keyword_score + recency_score, 3)
