#!/usr/bin/env python3
"""Pre-flight diagnostic for the Three Times Magazine newsroom.

Validates your entire configuration before you rely on the bot:

  * required environment variables are present and well-formed
  * the Telegram bot token is live (and reports the bot's @username)
  * the Anthropic API key works and the configured model is reachable
  * WordPress accepts the application password and grants publish rights
  * every RSS feed in config/sources.yaml resolves and parses

Run it on the machine that will host the bot:

    python scripts/doctor.py                 # local
    docker compose run --rm newsroom python scripts/doctor.py

Secrets are NEVER printed — tokens and passwords are shown only as a
masked fingerprint (e.g. ``sk-a…4f21``, 12 chars). The full output is safe
to paste into a chat or an issue when asking for help.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

# Allow running as `python scripts/doctor.py` from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import yaml  # noqa: E402

# Reuse the app's own block detection so the doctor and the running bot
# diagnose an intercepted request identically.
from app.services.wordpress import USER_AGENT as WP_USER_AGENT  # noqa: E402
from app.services.wordpress import _describe_block as describe_block  # noqa: E402

USER_AGENT = "Mozilla/5.0 (compatible; ThreeTimesNewsroom/1.0; +https://threetimesmag.com)"

GREEN, RED, YELLOW, DIM, BOLD, RESET = (
    "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[1m", "\033[0m"
)
if not sys.stdout.isatty() or os.getenv("NO_COLOR"):
    GREEN = RED = YELLOW = DIM = BOLD = RESET = ""

PASS, FAIL, WARN = f"{GREEN}pass{RESET}", f"{RED}FAIL{RESET}", f"{YELLOW}warn{RESET}"

_failures = 0
_warnings = 0


def result(status: str, label: str, detail: str = "") -> None:
    global _failures, _warnings
    if status is FAIL:
        _failures += 1
    elif status is WARN:
        _warnings += 1
    line = f"  [{status}] {label}"
    if detail:
        line += f"\n         {DIM}{detail}{RESET}"
    print(line)


def section(title: str) -> None:
    print(f"\n{BOLD}{title}{RESET}")


def fingerprint(secret: str | None) -> str:
    """Mask a secret so it can be discussed without being disclosed."""
    if not secret:
        return "(not set)"
    if len(secret) <= 10:
        return f"(set, {len(secret)} chars)"
    return f"{secret[:4]}…{secret[-4:]} ({len(secret)} chars)"


def load_dotenv(path: Path) -> None:
    """Minimal .env loader so the script works without extra dependencies."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# ── Checks ────────────────────────────────────────────────────────────────


def check_env() -> None:
    section("Environment")

    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not token:
        result(FAIL, "TELEGRAM_BOT_TOKEN", "Not set — the bot cannot start.")
    elif ":" not in token:
        result(FAIL, "TELEGRAM_BOT_TOKEN", "Malformed — expected the form 123456:ABC-...")
    else:
        result(PASS, f"TELEGRAM_BOT_TOKEN {fingerprint(token)}")

    admins = os.getenv("TELEGRAM_ADMIN_CHAT_IDS", "").strip()
    if not admins:
        result(
            FAIL,
            "TELEGRAM_ADMIN_CHAT_IDS",
            "EMPTY — anyone who finds your bot can operate the newsroom. "
            "Set this to your numeric chat ID (get it from @userinfobot).",
        )
    else:
        ids = [p.strip() for p in admins.split(",") if p.strip()]
        bad = [i for i in ids if not i.lstrip("-").isdigit()]
        if bad:
            result(FAIL, "TELEGRAM_ADMIN_CHAT_IDS", f"Not numeric: {', '.join(bad)}")
        else:
            result(PASS, f"TELEGRAM_ADMIN_CHAT_IDS — {len(ids)} admin(s) authorized")

    key = os.getenv("ANTHROPIC_API_KEY", "")
    if not key:
        result(WARN, "ANTHROPIC_API_KEY", "Not set — research/writing/editing disabled.")
    else:
        result(PASS, f"ANTHROPIC_API_KEY {fingerprint(key)}")

    wp_url = os.getenv("WORDPRESS_BASE_URL", "")
    if not wp_url:
        result(WARN, "WORDPRESS_BASE_URL", "Not set — publishing disabled.")
    elif "/wp-json" in wp_url or wp_url.rstrip("/").endswith("/wp-admin"):
        result(
            FAIL,
            "WORDPRESS_BASE_URL",
            f"Should be the site root, not an API path. Got: {wp_url}",
        )
    elif not wp_url.startswith("https://"):
        result(
            WARN,
            "WORDPRESS_BASE_URL",
            "Not HTTPS — your application password would travel in the clear.",
        )
    else:
        result(PASS, f"WORDPRESS_BASE_URL {wp_url}")

    wp_pass = os.getenv("WORDPRESS_APP_PASSWORD", "")
    if wp_url and not wp_pass:
        result(FAIL, "WORDPRESS_APP_PASSWORD", "Not set.")
    elif wp_pass:
        detail = ""
        if wp_pass != wp_pass.strip():
            detail = "Has leading/trailing whitespace — this will fail authentication."
            result(FAIL, f"WORDPRESS_APP_PASSWORD {fingerprint(wp_pass)}", detail)
        else:
            result(PASS, f"WORDPRESS_APP_PASSWORD {fingerprint(wp_pass)}")

    tz = os.getenv("TIMEZONE", "America/New_York")
    try:
        ZoneInfo(tz)
        now = datetime.now(ZoneInfo(tz))
        result(PASS, f"TIMEZONE {tz}", f"Local time is now {now:%Y-%m-%d %H:%M %Z}")
    except (ZoneInfoNotFoundError, ValueError):
        folded = tz.strip().lower()
        match = next((z for z in available_timezones() if z.lower() == folded), None)
        hint = (
            f"Did you mean '{match}'? IANA names are case-sensitive."
            if match
            else "Use a name like 'America/New_York' or 'UTC'."
        )
        result(FAIL, f"TIMEZONE '{tz}' is not a valid IANA timezone", hint)


async def check_telegram() -> None:
    section("Telegram")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not token or ":" not in token:
        result(WARN, "Bot token", "Skipped — token missing or malformed.")
        return
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(f"https://api.telegram.org/bot{token}/getMe")
        if r.status_code == 401:
            result(FAIL, "Bot token", "Rejected by Telegram (401). Re-issue via @BotFather.")
            return
        r.raise_for_status()
        bot = r.json()["result"]
        result(PASS, f"Bot token valid — @{bot['username']} ({bot['first_name']})")
    except httpx.HTTPError as exc:
        result(FAIL, "Bot token", f"Could not reach api.telegram.org: {exc}")


async def check_anthropic() -> None:
    section("Anthropic")
    key = os.getenv("ANTHROPIC_API_KEY", "")
    model = os.getenv("ANTHROPIC_MODEL", "claude-opus-5")
    if not key:
        result(WARN, "API key", "Skipped — ANTHROPIC_API_KEY not set.")
        return
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get("https://api.anthropic.com/v1/models", headers=headers)
            if r.status_code == 401:
                result(FAIL, "API key", "Rejected (401). Check the key in the Anthropic console.")
                return
            r.raise_for_status()
            available = {m["id"] for m in r.json().get("data", [])}
            result(PASS, f"API key valid — {len(available)} models available")

            m = await client.get(
                f"https://api.anthropic.com/v1/models/{model}", headers=headers
            )
            if m.status_code == 404:
                result(
                    FAIL,
                    f"Model '{model}'",
                    "Not available to this key. Set ANTHROPIC_MODEL to one you can use.",
                )
            else:
                m.raise_for_status()
                info = m.json()
                result(
                    PASS,
                    f"Model '{model}' reachable",
                    f"{info.get('display_name', model)} · "
                    f"context {info.get('max_input_tokens', '?')} · "
                    f"max output {info.get('max_tokens', '?')}",
                )
    except httpx.HTTPError as exc:
        result(FAIL, "Anthropic API", f"Request failed: {exc}")


async def check_wordpress() -> None:
    section("WordPress")
    base = os.getenv("WORDPRESS_BASE_URL", "").rstrip("/")
    user = os.getenv("WORDPRESS_USERNAME", "")
    password = os.getenv("WORDPRESS_APP_PASSWORD", "")
    if not (base and user and password):
        result(WARN, "Connection", "Skipped — WordPress not fully configured.")
        return

    api = f"{base}/wp-json/wp/v2"
    auth = (user, password)
    try:
        async with httpx.AsyncClient(
            auth=auth, timeout=30, follow_redirects=True,
            headers={"User-Agent": WP_USER_AGENT},
        ) as client:
            r = await client.get(f"{api}/posts", params={"per_page": 1})

            blocked = describe_block(r.status_code, r.headers, r.text)
            if blocked:
                result(FAIL, "Blocked before reaching WordPress", blocked)
                return

            if r.status_code == 404:
                result(
                    FAIL,
                    "REST API",
                    "404 at /wp-json/wp/v2 — the REST API may be disabled or "
                    "blocked by a security plugin.",
                )
                return
            if r.status_code in (401, 403):
                result(
                    FAIL,
                    "Authentication",
                    f"HTTP {r.status_code}. Verify the username and that the "
                    "application password has not been revoked.",
                )
                return
            r.raise_for_status()
            result(PASS, f"REST API reachable at {api}")

            me = await client.get(f"{api}/users/me", params={"context": "edit"})
            if me.status_code == 200:
                data = me.json()
                caps = data.get("capabilities", {}) or {}
                result(PASS, f"Authenticated as '{data.get('name', user)}'")
                for cap, label in (
                    ("publish_posts", "publish posts"),
                    ("upload_files", "upload media (featured images)"),
                    ("manage_categories", "create categories and tags"),
                ):
                    if caps.get(cap):
                        result(PASS, f"Permission: {label}")
                    else:
                        result(WARN, f"Permission missing: {label}",
                               f"Capability '{cap}' not granted to this user.")
            else:
                result(WARN, "Capabilities", f"Could not read user info (HTTP {me.status_code}).")
    except httpx.HTTPError as exc:
        result(FAIL, "Connection", f"Could not reach {base}: {exc}")


async def check_feeds() -> None:
    section("News feeds")
    import feedparser

    path = Path(__file__).resolve().parent.parent / "config" / "sources.yaml"
    if not path.exists():
        result(FAIL, "config/sources.yaml", "File not found.")
        return
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    jobs: list[tuple[str, str]] = [
        (cat["slug"], url)
        for cat in config.get("categories", [])
        for url in cat.get("feeds", [])
    ]
    if not jobs:
        result(FAIL, "config/sources.yaml", "No feeds defined.")
        return

    async def probe(client: httpx.AsyncClient, slug: str, url: str):
        try:
            r = await client.get(url, follow_redirects=True)
            if r.status_code != 200:
                return slug, url, f"HTTP {r.status_code}", 0
            parsed = feedparser.parse(r.content)
            return slug, url, "ok" if parsed.entries else "parsed, 0 entries", len(parsed.entries)
        except Exception as exc:  # noqa: BLE001 — report, don't raise
            return slug, url, type(exc).__name__, 0

    async with httpx.AsyncClient(timeout=25, headers={"User-Agent": USER_AGENT}) as client:
        results = await asyncio.gather(*(probe(client, s, u) for s, u in jobs))

    working = [r for r in results if r[2] == "ok"]
    broken = [r for r in results if r[2] != "ok"]

    for slug, url, _status, count in sorted(working):
        result(PASS, f"{slug:<17} {count:>3} entries", url)
    for slug, url, status, _ in sorted(broken):
        result(WARN, f"{slug:<17} {status}", url)

    print(f"\n  {BOLD}{len(working)}/{len(results)} feeds working{RESET}")
    if broken:
        print(
            f"  {DIM}Broken feeds are skipped at runtime and do not stop collection.\n"
            f"  Remove or replace them in config/sources.yaml, then run /collect.{RESET}"
        )
    if not working:
        print(
            f"  {YELLOW}No feeds reachable — if every one failed, check this host's "
            f"outbound network access rather than the URLs.{RESET}"
        )


async def main() -> int:
    print(f"{BOLD}Three Times Magazine — Newsroom Doctor{RESET}")
    print(f"{DIM}Secrets are masked; this output is safe to share.{RESET}")

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")

    check_env()
    await check_telegram()
    await check_anthropic()
    await check_wordpress()
    await check_feeds()

    section("Summary")
    if _failures:
        print(f"  {RED}{_failures} failure(s){RESET}, {_warnings} warning(s) — "
              "fix the failures before starting the bot.")
        return 1
    if _warnings:
        print(f"  {GREEN}No failures{RESET}, {_warnings} warning(s) — "
              "the bot will run, with the noted features degraded.")
        return 0
    print(f"  {GREEN}All checks passed. Start with: docker compose up -d{RESET}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        raise SystemExit(130)
