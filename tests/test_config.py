"""Tests for configuration parsing and platform compatibility."""

import pytest

from app.config import Settings

BASE = {"telegram_bot_token": "123456:ABC-token"}


def make(**overrides) -> Settings:
    return Settings(_env_file=None, **{**BASE, **overrides})


def test_token_must_be_well_formed():
    with pytest.raises(ValueError, match="TELEGRAM_BOT_TOKEN"):
        Settings(_env_file=None, telegram_bot_token="not-a-token")


def test_admin_chat_ids_parsing():
    assert make(telegram_admin_chat_ids="1, 2 ,3").admin_chat_ids == [1, 2, 3]
    assert make(telegram_admin_chat_ids="").admin_chat_ids == []
    # Garbage entries are skipped rather than crashing startup.
    assert make(telegram_admin_chat_ids="1,oops,3").admin_chat_ids == [1, 3]


def test_negative_chat_ids_supported_for_groups():
    assert make(telegram_admin_chat_ids="-1001234567890").admin_chat_ids == [
        -1001234567890
    ]


@pytest.mark.parametrize(
    "given,expected",
    [
        # Railway/Render/Heroku inject these forms when a Postgres add-on
        # is linked; both must be rewritten to the async driver.
        ("postgres://u:p@host:5432/db", "postgresql+asyncpg://u:p@host:5432/db"),
        ("postgresql://u:p@host:5432/db", "postgresql+asyncpg://u:p@host:5432/db"),
        # Already-async URLs are left alone.
        (
            "postgresql+asyncpg://u:p@host:5432/db",
            "postgresql+asyncpg://u:p@host:5432/db",
        ),
        ("sqlite+aiosqlite:///./data/newsroom.db", "sqlite+aiosqlite:///./data/newsroom.db"),
        # A bare sqlite URL gets the async driver too.
        ("sqlite:///./data/newsroom.db", "sqlite+aiosqlite:///./data/newsroom.db"),
    ],
)
def test_database_url_is_normalized_to_async_driver(given, expected):
    assert make(database_url=given).database_url == expected


def test_platform_port_overrides_api_port():
    # Railway et al. assign the port at runtime via $PORT.
    assert make(api_port=8080, port=54321).bind_port == 54321


def test_api_port_used_when_platform_port_absent():
    assert make(api_port=9000).bind_port == 9000
    assert make().bind_port == 8080


def test_feature_flags_reflect_credentials():
    off = make()
    assert not off.anthropic_configured
    assert not off.wordpress_configured

    on = make(
        anthropic_api_key="sk-ant-x",
        wordpress_base_url="https://mag.test",
        wordpress_username="editor",
        wordpress_app_password="pw",
    )
    assert on.anthropic_configured
    assert on.wordpress_configured


def test_wordpress_requires_all_three_fields():
    partial = make(wordpress_base_url="https://mag.test", wordpress_username="editor")
    assert not partial.wordpress_configured


def test_scheduled_generation_is_off_by_default():
    """Automated generation spends API credit, so it must be opt-in."""
    assert make().auto_generate_articles is False
    # Collection is free (RSS only) and stays on to keep a story queue.
    assert make().auto_collect_news is True
    # Auto-publishing must never be on without an explicit choice.
    assert make().auto_publish_approved is False


def test_generation_can_be_enabled_by_env():
    assert make(auto_generate_articles=True).auto_generate_articles is True
