"""Plain-text renderings of newsroom entities for Telegram messages."""

from __future__ import annotations

from app.database.models import Article, ArticleStatus
from app.utils.text import truncate

STATUS_LABELS = {
    ArticleStatus.DRAFT: "📝 Draft",
    ArticleStatus.APPROVED: "✅ Approved",
    ArticleStatus.SCHEDULED: "📅 Scheduled",
    ArticleStatus.PUBLISHED: "🚀 Published",
    ArticleStatus.PUBLISH_FAILED: "❌ Publish failed",
    ArticleStatus.DELETED: "🗑 Deleted",
}


def draft_card(article: Article) -> str:
    lines = [
        f"#{article.id} — {article.title}",
        "",
        f"Category: {article.category or ', '.join(article.suggested_categories or []) or '—'}",
        f"Words: {article.word_count} · Reading time: ~{article.reading_time_minutes} min",
        f"Status: {STATUS_LABELS.get(article.status, article.status.value)}",
    ]
    if article.subheadline:
        lines.insert(1, truncate(article.subheadline, 200))
    if article.scheduled_at:
        lines.append(f"Scheduled: {article.scheduled_at:%Y-%m-%d %H:%M} UTC")
    if article.wordpress_post_id:
        lines.append(f"WordPress post ID: {article.wordpress_post_id}")
    if article.tags:
        lines.append("Tags: " + ", ".join(article.tags[:8]))
    if article.excerpt:
        lines += ["", truncate(article.excerpt, 300)]
    return "\n".join(lines)


def full_article_text(article: Article) -> str:
    parts = [article.title.upper()]
    if article.subheadline:
        parts.append(article.subheadline)
    if article.featured_quote:
        parts.append(f"“{article.featured_quote}”")
    parts.append("")
    parts.append(article.body_markdown)
    return "\n\n".join(parts)


def social_captions_text(captions: dict[str, str]) -> str:
    order = ["threads", "instagram", "facebook", "bluesky", "linkedin", "newsletter"]
    blocks = []
    for platform in order:
        text = captions.get(platform)
        if text:
            blocks.append(f"— {platform.upper()} —\n{text}")
    return "\n\n".join(blocks) if blocks else "No captions generated yet."


def analytics_text(summary: dict) -> str:
    lines = [
        "📊 Newsroom Analytics",
        "",
        f"Articles generated: {summary['articles_generated']}",
        f"Articles published: {summary['articles_published']}",
        f"Published in last 7 days: {summary['published_last_7_days']}",
        f"Average word count: {summary['average_word_count']}",
        f"Research reports: {summary['research_reports']}",
    ]
    automation = summary.get("automation")
    if automation is not None:
        state = "🟢 ON" if automation else "🔴 OFF (paused)"
        lines.append(f"Scheduled generation: {state}")
        if automation:
            lines.append("  (~3 AI articles/day — /pause to stop)")
    if summary["top_categories"]:
        lines += ["", "Top categories:"]
        lines += [
            f"  • {row['category']}: {row['count']}" for row in summary["top_categories"]
        ]
    if summary["most_requested_topics"]:
        lines += ["", "Most researched topics:"]
        lines += [
            f"  • {truncate(row['topic'], 48)} ({row['count']})"
            for row in summary["most_requested_topics"]
        ]
    return "\n".join(lines)
