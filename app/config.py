"""Application configuration.

All runtime configuration comes from environment variables (or a local
``.env`` file) and is validated at startup by pydantic. Editorial settings
(article length, tone, schedule, automation toggles) have environment
defaults here but can be overridden at runtime through the Telegram
Settings menu; those overrides live in the ``settings`` database table.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Environment-driven application settings."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Telegram
    telegram_bot_token: str
    telegram_admin_chat_ids: str = ""

    # Anthropic
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5"
    research_max_web_searches: int = 8

    # WordPress
    wordpress_base_url: str = ""
    wordpress_username: str = ""
    wordpress_app_password: str = ""

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/newsroom.db"

    # Images
    image_provider: str = "placeholder"
    stability_api_key: str | None = None
    media_dir: Path = PROJECT_ROOT / "media"

    # Editorial defaults
    article_min_words: int = 1500
    article_max_words: int = 2100
    writing_style: str = "magazine feature"
    writing_tone: str = "engaging, authoritative, culturally fluent"
    timezone: str = "America/New_York"

    # Automation defaults.
    # Article generation is OFF by default: each run spends real API credit
    # on research and a full-length write, which should be an explicit
    # opt-in once the pipeline is verified end to end. Enable it from
    # Telegram (📅 Schedule → Auto-generate) or set
    # AUTO_GENERATE_ARTICLES=true. Collection is free (RSS only) and stays
    # on so there is always a story queue to generate from.
    auto_collect_news: bool = True
    auto_generate_articles: bool = False
    auto_publish_approved: bool = False
    auto_social_captions: bool = True

    # API server.
    # ``PORT`` is injected by most PaaS hosts (Railway, Render, Heroku,
    # Fly) and takes precedence over API_PORT so the app binds to whatever
    # the platform assigned. Locally, API_PORT (default 8080) applies.
    api_host: str = "0.0.0.0"
    api_port: int = 8080
    port: int | None = None

    # Paths
    sources_file: Path = PROJECT_ROOT / "config" / "sources.yaml"

    @field_validator("telegram_bot_token")
    @classmethod
    def _token_required(cls, value: str) -> str:
        if not value or ":" not in value:
            raise ValueError("TELEGRAM_BOT_TOKEN is missing or malformed")
        return value

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        """Reject an unknown timezone at load time with an actionable error.

        IANA keys are case-sensitive, so ``America/new_york`` is not a
        valid alias for ``America/New_York``. Left unchecked this surfaces
        as a bare ZoneInfoNotFoundError from deep inside scheduler setup;
        catching it here names the offending variable and suggests the
        correctly-cased match.
        """
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            hint = ""
            folded = value.strip().lower()
            match = next(
                (z for z in available_timezones() if z.lower() == folded), None
            )
            if match:
                hint = f" Did you mean '{match}'? IANA names are case-sensitive."
            raise ValueError(
                f"TIMEZONE '{value}' is not a valid IANA timezone.{hint} "
                "Use a name like 'America/New_York' or 'UTC'."
            ) from exc
        return value

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, value: str) -> str:
        """Normalize a sync database URL to its async driver.

        Managed Postgres add-ons (Railway, Render, Heroku) inject
        ``DATABASE_URL`` as ``postgres://`` or ``postgresql://``, which the
        async engine rejects. Rewrite those to ``postgresql+asyncpg://``,
        and bare ``sqlite://`` to ``sqlite+aiosqlite://``, so linking a
        managed database needs no manual edit.
        """
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+asyncpg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        if value.startswith("sqlite://") and "+aiosqlite" not in value:
            return value.replace("sqlite://", "sqlite+aiosqlite://", 1)
        return value

    @property
    def bind_port(self) -> int:
        """The port to bind the HTTP API to (platform-assigned wins)."""
        return self.port or self.api_port

    @property
    def admin_chat_ids(self) -> list[int]:
        """Parsed list of authorized Telegram chat IDs."""
        ids: list[int] = []
        for part in self.telegram_admin_chat_ids.split(","):
            part = part.strip()
            if part:
                try:
                    ids.append(int(part))
                except ValueError:
                    continue
        return ids

    @property
    def wordpress_configured(self) -> bool:
        return bool(
            self.wordpress_base_url
            and self.wordpress_username
            and self.wordpress_app_password
        )

    @property
    def anthropic_configured(self) -> bool:
        return bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
