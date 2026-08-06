"""Feed (news source) management from Telegram.

`config/sources.yaml` seeds the initial feed list, but on a container host
that file is baked into the image — changing it means a redeploy. These
commands let feeds be added, disabled, and inspected at runtime instead.

Runtime-added feeds are marked ``from_config=False`` so the startup sync
against sources.yaml leaves them alone.
"""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from app.bot import keyboards, tasks
from app.bot.auth import restricted
from app.utils.text import truncate

USAGE_ADD = (
    "Usage: /addfeed <category> <feed-url>\n\n"
    "Example:\n"
    "  /addfeed hip-hop https://example.com/feed/\n\n"
    "Run /sources to see the category slugs."
)


@restricted
async def cmd_sources(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """List every feed grouped by category, with its last-fetch state."""
    container = context.bot_data["container"]
    categories = {c.id: c for c in await container.category_repo.list_all()}
    sources = await container.source_repo.list_all()

    if not sources:
        await update.effective_message.reply_text(
            "No feeds configured. Add one with:\n" + USAGE_ADD
        )
        return

    by_category: dict[int, list] = {}
    for source in sources:
        by_category.setdefault(source.category_id, []).append(source)

    lines = ["📡 News sources\n"]
    for cat_id, items in sorted(
        by_category.items(), key=lambda kv: categories[kv[0]].name if kv[0] in categories else ""
    ):
        category = categories.get(cat_id)
        if category is None:
            continue
        state = "" if category.enabled else "  (category disabled)"
        lines.append(f"\n{category.name} — slug: {category.slug}{state}")
        for source in items:
            if not source.enabled:
                mark = "⛔"
            elif source.last_error:
                mark = "⚠️"
            elif source.last_fetched_at:
                mark = "✅"
            else:
                mark = "•"
            origin = "" if source.from_config else " (added here)"
            lines.append(f"  {mark} {source.url}{origin}")
            if source.last_error:
                lines.append(f"      last error: {truncate(source.last_error, 90)}")

    lines += [
        "\n\n✅ fetched  ⚠️ last fetch failed  ⛔ disabled  • never fetched",
        "\n/addfeed <category> <url> — add a feed",
        "/removefeed <url> — disable a feed",
        "/collect — fetch everything now",
    ]
    await tasks.send_long(context.bot, update.effective_chat.id, "\n".join(lines))


@restricted
async def cmd_addfeed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    args = context.args or []
    if len(args) < 2:
        await update.effective_message.reply_text(USAGE_ADD)
        return

    slug, url = args[0].strip().lower(), args[1].strip()
    if not url.startswith(("http://", "https://")):
        await update.effective_message.reply_text(
            "That doesn't look like a URL — it should start with https://"
        )
        return

    category = await container.category_repo.get_by_slug(slug)
    if category is None:
        available = ", ".join(c.slug for c in await container.category_repo.list_all())
        await update.effective_message.reply_text(
            f"No category with slug '{slug}'.\n\nAvailable: {available}"
        )
        return

    # Validate the feed before storing it, so a typo is caught immediately
    # rather than silently producing an always-failing source.
    await update.effective_message.reply_text(f"Checking {url} …")
    ok, detail = await _probe_feed(url)
    if not ok:
        await update.effective_message.reply_text(
            f"❌ Couldn't use that feed: {detail}\n\n"
            "It was not added. Check the URL — many sites publish theirs at "
            "/feed/ or /rss."
        )
        return

    await container.source_repo.upsert(category.id, url, from_config=False)
    await update.effective_message.reply_text(
        f"✅ Added to {category.name}: {url}\n{detail}\n\n"
        "Run /collect to pull stories from it now.",
        reply_markup=keyboards.main_menu(),
    )


@restricted
async def cmd_removefeed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    container = context.bot_data["container"]
    args = context.args or []
    if not args:
        await update.effective_message.reply_text(
            "Usage: /removefeed <feed-url>\n\nRun /sources to see the list."
        )
        return

    url = args[0].strip()
    if await container.source_repo.set_enabled_by_url(url, enabled=False):
        await update.effective_message.reply_text(
            f"⛔ Disabled: {url}\n\n"
            "Stories already collected from it are kept. Re-enable by adding "
            "it again with /addfeed."
        )
    else:
        await update.effective_message.reply_text(
            f"No feed matching that URL.\n\nRun /sources to see exact URLs — "
            f"they must match character for character.\nGot: {url}"
        )


async def _probe_feed(url: str) -> tuple[bool, str]:
    """Fetch and parse a feed URL. Returns (usable, human-readable detail)."""
    import asyncio

    import feedparser
    import httpx

    try:
        async with httpx.AsyncClient(
            timeout=25,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; ThreeTimesNewsroom/1.0)"},
        ) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        return False, f"could not connect ({type(exc).__name__})"

    if response.status_code != 200:
        return False, f"HTTP {response.status_code}"

    parsed = await asyncio.to_thread(feedparser.parse, response.content)
    if not parsed.entries:
        return False, "no entries found — it may not be an RSS/Atom feed"

    title = parsed.feed.get("title", "untitled")
    return True, f"“{title}” — {len(parsed.entries)} entries found"
