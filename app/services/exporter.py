"""Manual publishing export.

A path to getting an article onto the site when the REST API is
unreachable — a CDN/WAF blocking `/wp-json/`, WordPress down, or no
WordPress configured at all. Produces a self-contained HTML document that
pastes cleanly into the WordPress editor, plus the SEO fields to fill in
by hand.
"""

from __future__ import annotations

import html as html_escape

from app.database.models import Article
from app.services.publisher import Publisher


def article_html_document(article: Article) -> str:
    """A standalone HTML file whose body pastes into the WP editor.

    The article body is the same HTML the publisher would have sent, so a
    manual paste yields the same result as an API publish.
    """
    body = Publisher.render_html(article)
    title = html_escape.escape(article.title)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  body {{ max-width: 46rem; margin: 3rem auto; padding: 0 1.25rem;
         font: 17px/1.7 Georgia, 'Times New Roman', serif; color: #1a1a1a; }}
  h1 {{ font-size: 2.1rem; line-height: 1.2; margin-bottom: .4rem; }}
  h2 {{ font-size: 1.4rem; margin-top: 2.2rem; }}
  blockquote {{ margin: 1.6rem 0; padding-left: 1.1rem;
                border-left: 4px solid #d4622a; font-style: italic;
                color: #444; }}
  .meta {{ font: 13px/1.6 -apple-system, system-ui, sans-serif; color: #777;
           border-bottom: 1px solid #e5e5e5; padding-bottom: 1rem;
           margin-bottom: 2rem; }}
</style>
</head>
<body>
<h1>{title}</h1>
<p class="meta">{html_escape.escape(article.category or 'Uncategorized')} ·
{article.word_count} words · ~{article.reading_time_minutes} min read</p>
{body}
</body>
</html>
"""


def publishing_checklist(article: Article) -> str:
    """The fields to set by hand after pasting the body into WordPress."""
    lines = [
        f"📋 Publishing details for #{article.id}",
        "",
        "Paste the HTML into the WordPress editor, then set:",
        "",
        f"Title:\n{article.title}",
    ]
    if article.slug:
        lines += ["", f"URL slug:\n{article.slug}"]
    if article.excerpt:
        lines += ["", f"Excerpt:\n{article.excerpt}"]
    category = article.category or ", ".join(article.suggested_categories or [])
    if category:
        lines += ["", f"Category:\n{category}"]
    if article.tags:
        lines += ["", f"Tags:\n{', '.join(article.tags)}"]
    if article.seo_title:
        lines += ["", f"SEO title:\n{article.seo_title}"]
    meta = article.seo_description or article.meta_description
    if meta:
        lines += ["", f"Meta description:\n{meta}"]
    lines += [
        "",
        "Tip: in the WordPress block editor, paste into a single Paragraph "
        "block and it converts the headings, quote, and formatting "
        "automatically.",
    ]
    return "\n".join(lines)
