"""Tests for relevance ranking."""

from datetime import datetime, timedelta, timezone

from app.services.news.ranker import score_story

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc)
KEYWORDS = ["atlanta", "hip-hop"]


def test_title_match_scores_higher_than_summary_match():
    title_hit = score_story("Atlanta rising", None, KEYWORDS, None, now=NOW)
    summary_hit = score_story("City rising", "An Atlanta story", KEYWORDS, None, now=NOW)
    assert title_hit > summary_hit


def test_multiple_keywords_accumulate():
    one = score_story("Atlanta scene", None, KEYWORDS, None, now=NOW)
    two = score_story("Atlanta hip-hop scene", None, KEYWORDS, None, now=NOW)
    assert two > one


def test_recent_story_outranks_old_story():
    recent = score_story(
        "Atlanta news", None, KEYWORDS, NOW - timedelta(hours=1), now=NOW
    )
    old = score_story("Atlanta news", None, KEYWORDS, NOW - timedelta(hours=47), now=NOW)
    assert recent > old


def test_stories_older_than_window_get_no_recency_bonus():
    stale = score_story(
        "Atlanta news", None, KEYWORDS, NOW - timedelta(hours=200), now=NOW
    )
    undated = score_story("Atlanta news", None, KEYWORDS, None, now=NOW)
    assert stale == undated


def test_naive_datetimes_are_treated_as_utc():
    naive = score_story(
        "Atlanta", None, KEYWORDS, datetime(2026, 8, 1, 11, 0), now=NOW
    )
    aware = score_story(
        "Atlanta", None, KEYWORDS, datetime(2026, 8, 1, 11, 0, tzinfo=timezone.utc), now=NOW
    )
    assert naive == aware


def test_no_keyword_match_scores_zero_without_date():
    assert score_story("Unrelated headline", None, KEYWORDS, None, now=NOW) == 0.0
