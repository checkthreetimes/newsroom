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


class WordPressClient:
    def __init__(self, base_url: str, username: str, app_password: str) -> None:
        self._base = base_url.rstrip("/")
        self._auth = (username, app_password)

    @property
    def api_root(self) -> str:
        return f"{self._base}/wp-json/wp/v2"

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
        url = f"{self.api_root}{path}"
        async with httpx.AsyncClient(auth=self._auth, timeout=60) as client:
            try:
                response = await client.request(
                    method, url, json=json, params=params, content=content, headers=headers
                )
            except httpx.HTTPError as exc:
                raise WordPressError(f"WordPress request failed: {exc}") from exc
        if response.status_code >= 400:
            raise WordPressError(
                f"WordPress {method} {path} returned {response.status_code}: "
                f"{response.text[:300]}"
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
