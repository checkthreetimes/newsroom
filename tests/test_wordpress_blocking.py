"""Tests for WAF/CDN interception detection.

When something in front of WordPress (Cloudflare, Wordfence, Sucuri,
mod_security) answers instead of the REST API, the failure must be
reported as an interception with its fix — not as a credentials problem,
and never as a dump of raw challenge-page HTML.
"""

import httpx
import pytest

from app.services.wordpress import (
    WordPressBlockedError,
    WordPressClient,
    WordPressError,
    _describe_block,
)

CLOUDFLARE_CHALLENGE = (
    '<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>'
    '<meta name="robots" content="noindex,nofollow"></head><body>'
    '<div class="cf-browser-verification"></div></body></html>'
)
WORDFENCE_BLOCK = (
    "<html><body><h1>Your access to this site has been limited by the site "
    "owner</h1></body></html>"
)


def test_cloudflare_challenge_is_identified_with_the_fix():
    msg = _describe_block(403, {"cf-ray": "8a1b2c3d"}, CLOUDFLARE_CHALLENGE)
    assert msg is not None
    assert "Cloudflare bot challenge" in msg
    assert "/wp-json/" in msg
    # Must explicitly clear the credentials of suspicion.
    assert "not the problem" in msg
    # Must not leak the raw HTML.
    assert "<!DOCTYPE" not in msg


def test_wordfence_block_is_identified():
    msg = _describe_block(403, {}, WORDFENCE_BLOCK)
    assert msg is not None and "Wordfence" in msg


def test_generic_html_on_403_is_still_reported_as_interception():
    msg = _describe_block(403, {}, "<html><body>Forbidden</body></html>")
    assert msg is not None
    assert "never reached WordPress" in msg


def test_genuine_wordpress_json_error_is_not_treated_as_a_block():
    body = '{"code":"rest_cannot_create","message":"Sorry, you are not allowed."}'
    assert _describe_block(403, {}, body) is None


def test_non_blocking_statuses_ignored():
    assert _describe_block(404, {}, "<html>Not Found</html>") is None
    assert _describe_block(200, {}, "<html>ok</html>") is None



async def test_blocked_request_raises_blocked_error(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403, headers={"cf-ray": "8a1b"}, text=CLOUDFLARE_CHALLENGE
        )

    transport = httpx.MockTransport(handler)
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(**{**kw, "transport": transport})
    )

    client = WordPressClient("https://mag.test", "editor", "pw")
    with pytest.raises(WordPressBlockedError) as exc:
        await client.resolve_categories(["Music"])
    assert "Cloudflare" in str(exc.value)


async def test_wordpress_json_error_message_is_surfaced(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401, json={"code": "rest_forbidden", "message": "Invalid credentials."}
        )

    transport = httpx.MockTransport(handler)
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(**{**kw, "transport": transport})
    )

    client = WordPressClient("https://mag.test", "editor", "pw")
    with pytest.raises(WordPressError) as exc:
        await client.get_post(1)
    message = str(exc.value)
    assert "Invalid credentials." in message
    assert not isinstance(exc.value, WordPressBlockedError)


async def test_diagnose_reports_the_block_reason(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"cf-ray": "x"}, text=CLOUDFLARE_CHALLENGE)

    transport = httpx.MockTransport(handler)
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(**{**kw, "transport": transport})
    )

    ok, detail = await WordPressClient("https://mag.test", "e", "p").diagnose()
    assert ok is False
    assert "Cloudflare" in detail


async def test_diagnose_succeeds_when_reachable(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    transport = httpx.MockTransport(handler)
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(**{**kw, "transport": transport})
    )

    ok, detail = await WordPressClient("https://mag.test", "e", "p").diagnose()
    assert ok is True
    assert "mag.test" in detail
