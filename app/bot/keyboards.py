"""Inline keyboards for the bot UI.

Callback-data conventions (kept short — Telegram limits data to 64 bytes):

    menu:<section>           main-menu navigation
    gen:auto | gen:c:<id>    article generation
    res:new                  research prompt
    drafts:<page>            draft queue pagination
    d:<id>:<action>          per-draft actions
    img:<id>:<mode>          image generation for a draft
    sch:slot:<slot>          daily schedule slot config
    cat:<id>:toggle          category enable/disable
    set:<key>                settings edit
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from app.database.models import Article, ArticleStatus


def main_menu() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("📰 Generate Articles", callback_data="menu:generate"),
            InlineKeyboardButton("🔎 Research Topic", callback_data="menu:research"),
        ],
        [
            InlineKeyboardButton("📚 Draft Queue", callback_data="drafts:0"),
            InlineKeyboardButton("📝 Edit Draft", callback_data="menu:editinfo"),
        ],
        [
            InlineKeyboardButton("🖼 Generate Images", callback_data="menu:images"),
            InlineKeyboardButton("🚀 Publish", callback_data="menu:publish"),
        ],
        [
            InlineKeyboardButton("📅 Schedule", callback_data="menu:schedule"),
            InlineKeyboardButton("📂 Categories", callback_data="menu:categories"),
        ],
        [
            InlineKeyboardButton("📊 Analytics", callback_data="menu:analytics"),
            InlineKeyboardButton("⚙ Settings", callback_data="menu:settings"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def back_to_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬅️ Main Menu", callback_data="menu:main")]]
    )


def generate_menu(categories) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton("⚡ Top story (any category)", callback_data="gen:auto")]
    ]
    pair: list[InlineKeyboardButton] = []
    for cat in categories:
        pair.append(InlineKeyboardButton(cat.name, callback_data=f"gen:c:{cat.id}"))
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([InlineKeyboardButton("⬅️ Main Menu", callback_data="menu:main")])
    return InlineKeyboardMarkup(rows)


def drafts_list(articles, page: int, has_more: bool) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                f"#{a.id} · {a.title[:40]}", callback_data=f"d:{a.id}:view"
            )
        ]
        for a in articles
    ]
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️ Prev", callback_data=f"drafts:{page - 1}"))
    if has_more:
        nav.append(InlineKeyboardButton("Next ▶️", callback_data=f"drafts:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("⬅️ Main Menu", callback_data="menu:main")])
    return InlineKeyboardMarkup(rows)


def draft_actions(article: Article) -> InlineKeyboardMarkup:
    a = article.id
    rows = [
        [
            InlineKeyboardButton("📖 Read", callback_data=f"d:{a}:read"),
            InlineKeyboardButton("✏️ Edit", callback_data=f"d:{a}:edit"),
            InlineKeyboardButton("🔄 Rewrite", callback_data=f"d:{a}:rewrite"),
        ],
        [
            InlineKeyboardButton("✨ Improve", callback_data=f"d:{a}:improve"),
            InlineKeyboardButton("🖼 Image", callback_data=f"d:{a}:image"),
            InlineKeyboardButton("📣 Social", callback_data=f"d:{a}:social"),
        ],
        [
            InlineKeyboardButton("✅ Approve", callback_data=f"d:{a}:approve"),
            InlineKeyboardButton("🗑 Delete", callback_data=f"d:{a}:delete"),
            InlineKeyboardButton("📋 Duplicate", callback_data=f"d:{a}:dup"),
        ],
        [
            InlineKeyboardButton("📤 To WordPress", callback_data=f"d:{a}:wpdraft"),
            InlineKeyboardButton("📄 Export", callback_data=f"d:{a}:export"),
        ],
        [
            InlineKeyboardButton("📅 Schedule", callback_data=f"d:{a}:schedule"),
            InlineKeyboardButton("🚀 Publish", callback_data=f"d:{a}:publish"),
        ],
        [
            InlineKeyboardButton("📚 Draft Queue", callback_data="drafts:0"),
            InlineKeyboardButton("⬅️ Main Menu", callback_data="menu:main"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def image_modes(article_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🎨 Illustration", callback_data=f"img:{article_id}:illustration"
                ),
                InlineKeyboardButton(
                    "📊 Infographic", callback_data=f"img:{article_id}:infographic"
                ),
            ],
            [
                InlineKeyboardButton(
                    "📤 Upload my own", callback_data=f"img:{article_id}:upload"
                )
            ],
            [InlineKeyboardButton("⬅️ Back", callback_data=f"d:{article_id}:view")],
        ]
    )


def confirm_delete(article_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🗑 Yes, delete", callback_data=f"d:{article_id}:confirmdelete"
                ),
                InlineKeyboardButton("Cancel", callback_data=f"d:{article_id}:view"),
            ]
        ]
    )


def schedule_menu(slots: dict[str, str], automation: dict[str, bool]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                f"🌅 Morning · {slots['morning']}", callback_data="sch:slot:morning"
            )
        ],
        [
            InlineKeyboardButton(
                f"🌤 Afternoon · {slots['afternoon']}", callback_data="sch:slot:afternoon"
            )
        ],
        [
            InlineKeyboardButton(
                f"🌙 Evening · {slots['evening']}", callback_data="sch:slot:evening"
            )
        ],
        [
            InlineKeyboardButton(
                f"{'🟢' if automation['generate'] else '🔴'} Auto-generate",
                callback_data="sch:auto:generate",
            ),
            InlineKeyboardButton(
                f"{'🟢' if automation['collect'] else '🔴'} Auto-collect",
                callback_data="sch:auto:collect",
            ),
        ],
        [
            InlineKeyboardButton(
                f"{'🟢' if automation['publish'] else '🔴'} Auto-publish",
                callback_data="sch:auto:publish",
            )
        ],
        [InlineKeyboardButton("⬅️ Main Menu", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(rows)


def categories_menu(categories) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                f"{'🟢' if c.enabled else '🔴'} {c.name}",
                callback_data=f"cat:{c.id}:toggle",
            )
        ]
        for c in categories
    ]
    rows.append([InlineKeyboardButton("⬅️ Main Menu", callback_data="menu:main")])
    return InlineKeyboardMarkup(rows)


SETTING_LABELS: dict[str, str] = {
    "editorial.min_words": "Article min words",
    "editorial.max_words": "Article max words",
    "editorial.style": "Writing style",
    "editorial.tone": "Tone",
    "automation.publish_approved": "Auto-publish approved",
    "automation.generate_articles": "Auto-generate articles",
    "automation.collect_news": "Auto-collect news",
    "automation.social_captions": "Auto social captions",
    "images.provider": "Image provider",
    "wordpress.base_url": "WordPress URL",
}


def settings_menu(values: dict[str, str]) -> InlineKeyboardMarkup:
    rows = []
    for key, label in SETTING_LABELS.items():
        current = values.get(key, "—")
        rows.append(
            [
                InlineKeyboardButton(
                    f"{label}: {current[:24]}", callback_data=f"set:{key}"
                )
            ]
        )
    rows.append(
        [InlineKeyboardButton("🔌 Test WordPress", callback_data="set:test_wp")]
    )
    rows.append([InlineKeyboardButton("⬅️ Main Menu", callback_data="menu:main")])
    return InlineKeyboardMarkup(rows)


def publish_list(articles) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                f"#{a.id} · {_status_icon(a.status)} {a.title[:36]}",
                callback_data=f"d:{a.id}:view",
            )
        ]
        for a in articles
    ]
    rows.append([InlineKeyboardButton("⬅️ Main Menu", callback_data="menu:main")])
    return InlineKeyboardMarkup(rows)


def _status_icon(status: ArticleStatus) -> str:
    return {
        ArticleStatus.DRAFT: "📝",
        ArticleStatus.APPROVED: "✅",
        ArticleStatus.SCHEDULED: "📅",
        ArticleStatus.PUBLISHED: "🚀",
        ArticleStatus.PUBLISH_FAILED: "❌",
    }.get(status, "•")
