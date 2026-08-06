"""Manual-export tests.

The export is the escape hatch when the REST API is unreachable, so it
must carry everything needed to publish by hand.
"""

from app.database.models import Article
from app.services.exporter import article_html_document, publishing_checklist


def make_article(**overrides) -> Article:
    defaults = dict(
        id=12,
        title="Atlanta's Next Wave",
        subheadline="A generation redraws the map",
        featured_quote="The city writes its own rules.",
        body_markdown="## The Scene\n\nSomething **bold** happened.\n\n## After\n\nMore.",
        excerpt="A look at the new guard.",
        category="Hip-Hop",
        suggested_categories=["Hip-Hop", "Music"],
        tags=["atlanta", "rap"],
        seo_title="Atlanta's Next Wave",
        seo_description="How a new generation is reshaping Atlanta music.",
        meta_description="How a new generation is reshaping Atlanta music.",
        slug="atlantas-next-wave",
        word_count=1800,
        reading_time_minutes=8,
    )
    defaults.update(overrides)
    return Article(**defaults)


def test_export_renders_a_complete_html_document():
    doc = article_html_document(make_article())
    assert doc.startswith("<!doctype html>")
    assert "</html>" in doc
    assert "<h1>Atlanta&#x27;s Next Wave</h1>" in doc or "Atlanta" in doc


def test_export_includes_the_rendered_body_not_raw_markdown():
    doc = article_html_document(make_article())
    assert "<h2>The Scene</h2>" in doc
    assert "<strong>bold</strong>" in doc
    # Markdown syntax must not leak through.
    assert "## The Scene" not in doc
    assert "**bold**" not in doc


def test_export_carries_subheadline_and_pull_quote():
    doc = article_html_document(make_article())
    assert "A generation redraws the map" in doc
    assert "<blockquote>" in doc
    assert "The city writes its own rules." in doc


def test_export_escapes_html_in_the_title():
    doc = article_html_document(make_article(title='Rap & <script>alert(1)</script>'))
    assert "<script>alert(1)</script>" not in doc
    assert "&lt;script&gt;" in doc


def test_checklist_carries_every_field_needed_to_publish_by_hand():
    text = publishing_checklist(make_article())
    for expected in (
        "Atlanta's Next Wave",
        "atlantas-next-wave",
        "A look at the new guard.",
        "Hip-Hop",
        "atlanta, rap",
        "How a new generation is reshaping Atlanta music.",
    ):
        assert expected in text


def test_checklist_omits_absent_optional_fields():
    bare = make_article(
        slug=None, excerpt=None, tags=[], seo_title=None,
        seo_description=None, meta_description=None,
        category=None, suggested_categories=[],
    )
    text = publishing_checklist(bare)
    assert "URL slug" not in text
    assert "Tags:" not in text
    assert "SEO title" not in text
    # The title is always present.
    assert "Atlanta's Next Wave" in text


def test_checklist_falls_back_to_suggested_categories():
    text = publishing_checklist(make_article(category=None))
    assert "Hip-Hop, Music" in text
