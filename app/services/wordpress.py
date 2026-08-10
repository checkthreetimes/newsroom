"""WordPress REST API client.

Talks to a self-hosted WordPress site via the core REST API
(``/wp-json/wp/v2``) using an Application Password. Supports draft
create/update, publish, scheduled publication, delete, featured-media
upload, category/tag resolution (create-if-missing), SEO metadata via
``meta``/``excerpt``/``slug``, and reading revision history.

SEO fields are written to post meta using Yoast keys (``_yoast_wpseo_*``)
— harmless when Yoast is absent, picked up automatically when present.
"""

from __future__ import annotations

import mimetypes
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from app.logging_config import get_logger

log = get_logger(__name__)


class WordPressError(RuntimeError):
    pass


class WordPressBlockedError(WordPressError):
    """The request never reached WordPress — a WAF/CDN intercepted it."""


# A browser-ish UA. Bot-protection layers challenge the default
# ``python-httpx/x.y`` signature far more aggressively.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 ThreeTimesNewsroom/1.0"
)

# Fingerprints of interception pages, mapped to the fix for each.
_BLOCK_SIGNATURES: tuple[tuple[str, str, str], ...] = (
    (
        "just a moment",
        "Cloudflare bot challenge",
        "In Cloudflare: Security → WAF → Tools, or a Configuration Rule, "
        "add a rule that SKIPS Bot Fight Mode / Browser Integrity Check for "
        "URI path starting with /wp-json/. Turning off 'Under Attack' mode "
        "also clears it.",
    ),
    (
        "cf-browser-verification",
        "Cloudflare browser verification",
        "Add a Cloudflare WAF skip rule for /wp-json/*.",
    ),
    (
        "attention required",
        "Cloudflare firewall rule",
        "A Cloudflare WAF rule is blocking this path. Add an exception for "
        "/wp-json/* in Security → WAF.",
    ),
    (
        "your access to this site has been limited",
        "Wordfence block",
        "In Wordfence → Firewall → Allowlisted services, allow the REST API, "
        "or allowlist this server's outbound IP.",
    ),
    (
        "sucuri website firewall",
        "Sucuri firewall block",
        "Allowlist this server's outbound IP in the Sucuri dashboard.",
    ),
    (
        "not acceptable",
        "mod_security block",
        "Ask your host to allowlist /wp-json/ requests in mod_security.",
    ),
)


def _describe_block(status: int, headers, body: str) -> str | None:
    """Return an actionable message if this looks like a WAF/CDN block.

    WordPress's own auth failures return JSON; an HTML page on an API
    endpoint means something in front of WordPress answered instead.
    """
    if status not in (403, 406, 429, 503):
        return None
    lowered = body[:4000].lower()
    for needle, name, remedy in _BLOCK_SIGNATURES:
        if needle in lowered:
            via = " (via Cloudflare)" if headers.get("cf-ray") else ""
            return (
                f"{name}{via} intercepted the request — it never reached "
                f"WordPress, so your username and application password are "
                f"not the problem.\n\nFix: {remedy}"
            )
    if "<html" in lowered and headers.get("cf-ray"):
        return (
            "Cloudflare returned an HTML page instead of the WordPress REST "
            f"API (HTTP {status}). The request never reached WordPress.\n\n"
            "Fix: add a Cloudflare WAF skip rule for URI path /wp-json/*."
        )
    if "<html" in lowered:
        return (
            f"A security layer in front of WordPress returned an HTML page "
            f"(HTTP {status}) instead of the REST API, so the request never "
            "reached WordPress. Check your CDN, WAF, or security plugin for "
            "a rule covering /wp-json/*."
        )
    return None


class WordPressClient:
    """REST client with an automatic path-style fallback.

    WordPress exposes the same REST API two ways: the pretty permalink
    ``/wp-json/wp/v2/...`` and the query-string form
    ``/?rest_route=/wp/v2/...``. WAF and CDN rules are almost always
    written against the ``/wp-json/`` *path*, so when that form is
    intercepted the query-string form frequently succeeds. On a block the
    client retries once via ``rest_route`` and, if that works, sticks with
    it for the rest of the session.

    This matters on hosts where the CDN is bundled by the provider
    (Bluehost, GoDaddy, and similar) and the operator has no WAF controls.
    """

    def __init__(self, base_url: str, username: str, app_password: str) -> None:
        self._base = base_url.rstrip("/")
        self._auth = (username, app_password)
        self._use_rest_route = False

    @property
    def api_root(self) -> str:
        return f"{self._base}/wp-json/wp/v2"

    @property
    def using_fallback_routing(self) -> bool:
        return self._use_rest_route

    def _build(
        self, path: str, params: dict | None, rest_route: bool
    ) -> tuple[str, dict]:
        """Return the (url, params) pair for the chosen routing style."""
        if rest_route:
            return f"{self._base}/", {**(params or {}), "rest_route": f"/wp/v2{path}"}
        return f"{self.api_root}{path}", dict(params or {})

    async def _send(
        self,
        method: str,
        path: str,
        *,
        json: dict | None,
        params: dict | None,
        content: bytes | None,
        headers: dict | None,
        rest_route: bool,
    ) -> httpx.Response:
        url, query = self._build(path, params, rest_route)
        request_headers = {"User-Agent": USER_AGENT, **(headers or {})}
        async with httpx.AsyncClient(
            auth=self._auth, timeout=60, follow_redirects=True
        ) as client:
            try:
                return await client.request(
                    method,
                    url,
                    json=json,
                    params=query or None,
                    content=content,
                    headers=request_headers,
                )
            except httpx.HTTPError as exc:
                raise WordPressError(f"WordPress request failed: {exc}") from exc

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict | None = None,
        params: dict | None = None,
        content: bytes | None = None,
        headers: dict | None = None,
    ) -> Any:
        response = await self._send(
            method, path, json=json, params=params, content=content,
            headers=headers, rest_route=self._use_rest_route,
        )

        blocked = (
            _describe_block(response.status_code, response.headers, response.text)
            if response.status_code >= 400
            else None
        )

        # Blocked on the /wp-json/ path — retry once via ?rest_route=,
        # which most path-based WAF rules don't match.
        if blocked and not self._use_rest_route:
            log.info("wp_retrying_via_rest_route", path=path)
            retry = await self._send(
                method, path, json=json, params=params, content=content,
                headers=headers, rest_route=True,
            )
            retry_blocked = (
                _describe_block(retry.status_code, retry.headers, retry.text)
                if retry.status_code >= 400
                else None
            )
            if not retry_blocked:
                self._use_rest_route = True
                log.info("wp_rest_route_fallback_active")
                response, blocked = retry, None
            else:
                blocked += (
                    "\n\nThe ?rest_route= fallback was blocked too, so the "
                    "rule matches on something other than the URL path — "
                    "usually the request signature or the absence of a "
                    "browser session. No client-side workaround gets past "
                    "that; it has to be changed where the block is applied "
                    "(named above).\n\n"
                    "Meanwhile: press 📄 Export on the draft to get a "
                    "ready-to-paste HTML file and its SEO fields."
                )

        if response.status_code >= 400:
            if blocked:
                log.warning(
                    "wp_request_blocked",
                    path=path,
                    status=response.status_code,
                    cf_ray=response.headers.get("cf-ray"),
                )
                raise WordPressBlockedError(blocked)
            # WordPress's own errors are JSON; surface its message, not raw HTML.
            detail = response.text[:300]
            try:
                payload = response.json()
                detail = payload.get("message", detail)
            except ValueError:
                pass
            raise WordPressError(
                f"WordPress {method} {path} returned {response.status_code}: {detail}"
            )
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def check_connection(self) -> bool:
        try:
            await self._request("GET", "/posts", params={"per_page": 1})
            return True
        except WordPressError:
            return False

    async def diagnose(self) -> tuple[bool, str]:
        """Check the connection and explain any failure.

        Returns ``(ok, message)`` where the message is safe to show an
        operator — a WAF interception is reported as such, with the fix,
        rather than as a credentials problem.
        """
        try:
            await self._request("GET", "/posts", params={"per_page": 1})
        except WordPressBlockedError as exc:
            return False, str(exc)
        except WordPressError as exc:
            return False, str(exc)
        if self._use_rest_route:
            return True, (
                f"Connected to {self._base} using the ?rest_route= fallback — "
                "/wp-json/ is blocked by a CDN or firewall, but the "
                "query-string form works, so publishing will function "
                "normally."
            )
        return True, f"Connected to {self.api_root}"

    # ── Posts ──────────────────────────────────────────────────────────────

    async def create_post(
        self,
        *,
        title: str,
        content_html: str,
        status: str = "draft",
        excerpt: str | None = None,
        slug: str | None = None,
        category_ids: list[int] | None = None,
        tag_ids: list[int] | None = None,
        featured_media_id: int | None = None,
        scheduled_at: datetime | None = None,
        meta: dict | None = None,
    ) -> dict:
        payload: dict[str, Any] = {"title": title, "content": content_html, "status": status}
        if excerpt:
            payload["excerpt"] = excerpt
        if slug:
            payload["slug"] = slug
        if category_ids:
            payload["categories"] = category_ids
        if tag_ids:
            payload["tags"] = tag_ids
        if featured_media_id:
            payload["featured_media"] = featured_media_id
        if scheduled_at is not None:
            payload["status"] = "future"
            payload["date_gmt"] = scheduled_at.strftime("%Y-%m-%dT%H:%M:%S")
        if meta:
            payload["meta"] = meta
        post = await self._request("POST", "/posts", json=payload)
        log.info("wp_post_created", post_id=post["id"], status=payload["status"])
        return post

    async def update_post(self, post_id: int, **fields: Any) -> dict:
        payload: dict[str, Any] = {}
        mapping = {
            "title": "title",
            "content_html": "content",
            "status": "status",
            "excerpt": "excerpt",
            "slug": "slug",
            "category_ids": "categories",
            "tag_ids": "tags",
            "featured_media_id": "featured_media",
            "meta": "meta",
        }
        for key, wp_key in mapping.items():
            if key in fields and fields[key] is not None:
                payload[wp_key] = fields[key]
        if fields.get("scheduled_at") is not None:
            payload["status"] = "future"
            payload["date_gmt"] = fields["scheduled_at"].strftime("%Y-%m-%dT%H:%M:%S")
        return await self._request("POST", f"/posts/{post_id}", json=payload)

    async def publish_post(self, post_id: int) -> dict:
        return await self._request("POST", f"/posts/{post_id}", json={"status": "publish"})

    async def delete_post(self, post_id: int, force: bool = False) -> None:
        await self._request("DELETE", f"/posts/{post_id}", params={"force": str(force).lower()})

    async def get_post(self, post_id: int) -> dict:
        return await self._request("GET", f"/posts/{post_id}")

    async def get_revisions(self, post_id: int) -> list[dict]:
        return await self._request("GET", f"/posts/{post_id}/revisions") or []

    # ── Media ──────────────────────────────────────────────────────────────

    async def upload_media(self, file_path: Path, title: str | None = None) -> dict:
        file_path = Path(file_path)
        mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        headers = {
            "Content-Disposition": f'attachment; filename="{file_path.name}"',
            "Content-Type": mime,
        }
        media = await self._request(
            "POST", "/media", content=file_path.read_bytes(), headers=headers
        )
        if title:
            await self._request("POST", f"/media/{media['id']}", json={"title": title})
        log.info("wp_media_uploaded", media_id=media["id"])
        return media

    # ── Taxonomies ─────────────────────────────────────────────────────────

    async def _resolve_term(self, taxonomy: str, name: str) -> int:
        """Find a category/tag by name, creating it if missing."""
        existing = await self._request(
            "GET", f"/{taxonomy}", params={"search": name, "per_page": 20}
        )
        for term in existing or []:
            if term["name"].lower() == name.lower():
                return term["id"]
        created = await self._request("POST", f"/{taxonomy}", json={"name": name})
        return created["id"]

    async def resolve_categories(self, names: list[str]) -> list[int]:
        return [await self._resolve_term("categories", n) for n in names if n.strip()]

    async def resolve_tags(self, names: list[str]) -> list[int]:
        return [await self._resolve_term("tags", n) for n in names if n.strip()]


def seo_meta(seo_title: str | None, seo_description: str | None, meta_description: str | None) -> dict:
    """Build the post ``meta`` payload for SEO fields (Yoast keys)."""
    meta: dict[str, str] = {}
    if seo_title:
        meta["_yoast_wpseo_title"] = seo_title
    if seo_description or meta_description:
        meta["_yoast_wpseo_metadesc"] = seo_description or meta_description or ""
    return meta
