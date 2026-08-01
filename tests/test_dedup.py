"""Tests for story deduplication."""

from app.services.news.dedup import canonical_url, normalized_title, story_hash, title_hash


def test_canonical_url_strips_tracking_params():
    assert canonical_url(
        "https://Example.com/story/?utm_source=twitter&id=5"
    ) == "https://example.com/story?id=5"


def test_canonical_url_strips_trailing_slash_and_fragment():
    assert canonical_url("https://example.com/story/#top") == "https://example.com/story"


def test_normalized_title_ignores_case_and_punctuation():
    assert normalized_title("Kendrick's NEW Album!") == normalized_title(
        "kendricks new album"
    )


def test_story_hash_is_stable_across_tracking_variants():
    a = story_hash("Big News", "https://site.com/a?utm_campaign=x")
    b = story_hash("Big  News!", "https://site.com/a/")
    assert a == b


def test_story_hash_differs_for_different_stories():
    assert story_hash("Story A", "https://site.com/a") != story_hash(
        "Story B", "https://site.com/b"
    )


def test_title_hash_matches_across_outlets():
    assert title_hash("Same Headline") == title_hash("same headline!")
