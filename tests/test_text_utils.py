"""Tests for text helpers."""

from app.utils.text import (
    TELEGRAM_MESSAGE_LIMIT,
    chunk_text,
    reading_time_minutes,
    slugify,
    truncate,
    word_count,
)


def test_slugify_strips_punctuation_and_case():
    assert slugify("Atlanta's Housing Crisis: What's Next?") == "atlanta-s-housing-crisis-what-s-next"


def test_slugify_handles_unicode_and_empty():
    assert slugify("Café Culture") == "cafe-culture"
    assert slugify("!!!") == "article"


def test_slugify_respects_max_length():
    assert len(slugify("word " * 100, max_length=20)) <= 20


def test_word_count_and_reading_time():
    text = " ".join(["word"] * 450)
    assert word_count(text) == 450
    assert reading_time_minutes(text) == 2


def test_reading_time_is_at_least_one_minute():
    assert reading_time_minutes("short") == 1


def test_chunk_text_returns_single_chunk_when_short():
    assert chunk_text("hello") == ["hello"]
    assert chunk_text("") == []


def test_chunk_text_splits_within_limit():
    text = "\n\n".join(["paragraph " * 50] * 40)
    chunks = chunk_text(text)
    assert len(chunks) > 1
    assert all(len(chunk) <= TELEGRAM_MESSAGE_LIMIT for chunk in chunks)
    # No content is dropped (whitespace at split points may differ).
    assert "".join(chunks).replace(" ", "").replace("\n", "") == (
        text.replace(" ", "").replace("\n", "")
    )


def test_truncate():
    assert truncate("hello world", 20) == "hello world"
    assert truncate("hello world", 8).endswith("…")
    assert len(truncate("hello world", 8)) == 8
