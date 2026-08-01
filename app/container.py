"""Dependency container.

Builds and wires every service once at startup. Bot handlers reach it via
``context.bot_data["container"]``; the FastAPI app via ``app.state``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.database.engine import create_engine, create_session_factory
from app.database.repositories import (
    AnalyticsRepository,
    ArticleRepository,
    CategoryRepository,
    ImageRepository,
    MessageLogRepository,
    ResearchRepository,
    SettingsRepository,
    SourceRepository,
    StoryRepository,
)
from app.services.ai.client import ClaudeClient
from app.services.ai.editor import Editor
from app.services.ai.researcher import Researcher
from app.services.ai.social import SocialWriter
from app.services.ai.writer import Writer
from app.services.images import build_image_provider
from app.services.news.collector import NewsCollector
from app.services.notifications import Notifier
from app.services.pipeline import NewsroomPipeline
from app.services.publisher import Publisher
from app.services.wordpress import WordPressClient


@dataclass
class Container:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]

    # Repositories
    category_repo: CategoryRepository = field(init=False)
    source_repo: SourceRepository = field(init=False)
    story_repo: StoryRepository = field(init=False)
    research_repo: ResearchRepository = field(init=False)
    article_repo: ArticleRepository = field(init=False)
    image_repo: ImageRepository = field(init=False)
    message_log: MessageLogRepository = field(init=False)
    analytics_repo: AnalyticsRepository = field(init=False)
    settings_repo: SettingsRepository = field(init=False)

    # Services
    ai: ClaudeClient | None = field(init=False, default=None)
    collector: NewsCollector = field(init=False)
    pipeline: NewsroomPipeline = field(init=False)
    publisher: Publisher = field(init=False)
    notifier: Notifier = field(init=False)
    wordpress: WordPressClient | None = field(init=False, default=None)
    scheduler: Any = field(init=False, default=None)  # NewsroomScheduler (set in main)

    def __post_init__(self) -> None:
        sf = self.session_factory
        self.category_repo = CategoryRepository(sf)
        self.source_repo = SourceRepository(sf)
        self.story_repo = StoryRepository(sf)
        self.research_repo = ResearchRepository(sf)
        self.article_repo = ArticleRepository(sf)
        self.image_repo = ImageRepository(sf)
        self.message_log = MessageLogRepository(sf)
        self.analytics_repo = AnalyticsRepository(sf)
        self.settings_repo = SettingsRepository(sf)

        s = self.settings
        if s.anthropic_configured:
            self.ai = ClaudeClient(api_key=s.anthropic_api_key, model=s.anthropic_model)

        researcher = Researcher(self.ai, max_web_searches=s.research_max_web_searches) if self.ai else None
        writer = (
            Writer(
                self.ai,
                min_words=s.article_min_words,
                max_words=s.article_max_words,
                style=s.writing_style,
                tone=s.writing_tone,
            )
            if self.ai
            else None
        )
        editor = Editor(self.ai) if self.ai else None
        social = SocialWriter(self.ai) if self.ai else None

        image_provider = build_image_provider(
            s.image_provider, s.media_dir, s.stability_api_key
        )

        self.collector = NewsCollector(
            self.category_repo, self.source_repo, self.story_repo, s.sources_file
        )
        self.pipeline = NewsroomPipeline(
            researcher=researcher,
            writer=writer,
            editor=editor,
            social=social,
            image_provider=image_provider,
            articles=self.article_repo,
            research=self.research_repo,
            stories=self.story_repo,
            categories=self.category_repo,
            images=self.image_repo,
            analytics=self.analytics_repo,
        )

        if s.wordpress_configured:
            self.wordpress = WordPressClient(
                s.wordpress_base_url, s.wordpress_username, s.wordpress_app_password
            )
        self.publisher = Publisher(
            wordpress=self.wordpress,
            articles=self.article_repo,
            images=self.image_repo,
            analytics=self.analytics_repo,
            social=social,
            auto_social=s.auto_social_captions,
        )
        self.notifier = Notifier(s.admin_chat_ids)

    def require_ai(self) -> ClaudeClient:
        if self.ai is None:
            raise RuntimeError(
                "AI features are disabled: ANTHROPIC_API_KEY is not set."
            )
        return self.ai


def build_container(settings: Settings) -> Container:
    engine = create_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    return Container(settings=settings, engine=engine, session_factory=session_factory)
