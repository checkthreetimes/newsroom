# Three Times Magazine — AI Newsroom

A production-ready Telegram bot that runs a complete AI newsroom for
**Three Times Magazine**: it discovers news across 13 culture beats,
researches stories with Claude and live web search, writes 1500–2100-word
magazine features, supports conversational editorial review inside
Telegram, generates featured images, and publishes to a self-hosted
WordPress site.

Everything is operated from a Telegram chat.

---

## Table of contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Installation](#installation)
  - [Docker (recommended)](#docker-recommended)
  - [Local Python](#local-python)
- [Configuration](#configuration)
  - [Telegram](#telegram)
  - [Anthropic](#anthropic)
  - [WordPress](#wordpress)
  - [Images](#images)
  - [Database](#database)
- [Using the bot](#using-the-bot)
  - [Main menu](#main-menu)
  - [Commands](#commands)
  - [Editorial workflow](#editorial-workflow)
  - [Natural-language editing](#natural-language-editing)
- [News sources](#news-sources)
- [Automation & scheduling](#automation--scheduling)
- [HTTP API](#http-api)
- [Development](#development)
- [Extending the system](#extending-the-system)
- [Troubleshooting](#troubleshooting)

---

## What it does

| Capability | Details |
|---|---|
| **News collection** | Pulls RSS/Atom feeds across 13 categories several times a day, deduplicates syndicated copies, and ranks stories by keyword relevance + recency. |
| **AI research** | For any story or topic, produces a report with a timeline, background, key people, organizations, statistics, quotes, historical context, community reactions, and an internal source list — grounded in live web search. |
| **AI writing** | Long-form magazine features (1500–2100 words) with headline, subheadline, pull-quote, six-part narrative structure, excerpt, categories, tags, SEO title/description, meta description, URL slug, word count, and reading time. |
| **Creative writing** | `/write horror story`, `/write poetry`, `/write film review`, `/write investigative feature` — any custom brief, publishable like any other draft. |
| **Editorial review** | Every article stays a draft until approved. Read, Edit, Rewrite, Improve, Generate Image, Approve, Delete, Schedule, Publish, Duplicate — all from inline buttons. |
| **Conversational editing** | "Reduce to 1700 words", "focus more on Atlanta", "change the tone to investigative", "add more statistics" — plain English, with every prior version snapshotted. |
| **Images** | AI illustration, AI infographic, or your own licensed upload. Uploaded to WordPress as the featured image. |
| **WordPress** | Draft create/update, publish, schedule, delete, media upload, category/tag assignment (created if missing), SEO metadata, custom fields, revision history. |
| **Social** | Threads, Instagram, Facebook, Bluesky, LinkedIn, and newsletter copy generated on publish. |
| **Analytics** | Articles generated/published, average word count, top categories, publishing frequency, most-researched topics. |
| **Notifications** | Research complete, drafts ready, publish success/failure, WordPress connection failures, image failures. |

---

## Architecture

```
app/
├── main.py                  entrypoint: bot + scheduler + API in one process
├── config.py                env-driven settings (pydantic, validated at boot)
├── container.py             dependency container — builds and wires everything
├── logging_config.py        structlog (console locally, JSON in Docker)
│
├── database/
│   ├── models.py            ORM: categories, sources, stories, research,
│   │                        articles, revisions, images, messages,
│   │                        analytics, settings
│   ├── engine.py            async engine + session factory + schema init
│   └── repositories.py      one repository per aggregate; no inline queries
│
├── services/
│   ├── ai/
│   │   ├── client.py        Claude wrapper: streaming, retries, refusals,
│   │   │                    pause_turn continuation
│   │   ├── researcher.py    structured research + web search
│   │   ├── writer.py        article generation (JSON-schema constrained)
│   │   ├── editor.py        natural-language revision
│   │   ├── social.py        platform-native captions
│   │   └── schemas.py       JSON schemas for structured output
│   ├── news/
│   │   ├── collector.py     feed sync + fetch + store
│   │   ├── dedup.py         canonical URLs, normalized titles, hashes
│   │   └── ranker.py        relevance + recency scoring
│   ├── images/              provider interface + placeholder + Stability AI
│   ├── wordpress.py         REST client (posts, media, taxonomies, revisions)
│   ├── pipeline.py          research → write → save → edit → illustrate
│   ├── publisher.py         markdown→HTML, publish/schedule/delete, social
│   ├── scheduler.py         APScheduler automation jobs
│   └── notifications.py     operator alerts to Telegram
│
├── bot/
│   ├── auth.py              admin-chat allowlist + audit logging
│   ├── keyboards.py         inline keyboards + callback-data conventions
│   ├── views.py             message rendering
│   ├── tasks.py             background task spawning + long-message chunking
│   └── handlers/            one module per menu section
│
└── api/server.py            FastAPI status/control surface
```

**Design notes**

- Async throughout; long AI calls run as background tasks so the bot never
  blocks.
- Every layer is injected via `Container`, so services are unit-testable
  without a live Telegram, Anthropic, or WordPress connection.
- Repositories open short-lived sessions per call — safe to share across
  concurrent asyncio tasks.
- Failures are contained: a bad feed doesn't stop collection, a caption
  failure doesn't block publishing, a missing API key disables one
  subsystem rather than crashing the app.

---

## Installation

### Docker (recommended)

```bash
git clone <your-repo-url> newsroom
cd newsroom

cp .env.example .env
$EDITOR .env          # fill in the required values (see Configuration)

python scripts/doctor.py      # verify everything before first boot
docker compose up -d --build
docker compose logs -f newsroom
```

Open Telegram, message your bot, and send `/start`.

Data persists in `./data` (SQLite) and `./media` (generated images);
`./config/sources.yaml` is mounted read-only so you can edit feeds without
rebuilding.

### Railway

Railway builds the `Dockerfile` automatically and reads `railway.json`
for the start command, health check, and restart policy.

**1. Deploy the repo.** *New Project → Deploy from GitHub repo* → pick this
repo and the branch.

**2. Add a database.** Railway's filesystem is wiped on every redeploy, so
SQLite on the default path would lose every draft. Two options:

- *Recommended* — **+ New → Database → PostgreSQL**, then in the newsroom
  service's **Variables** tab add a reference variable
  `DATABASE_URL = ${{Postgres.DATABASE_URL}}`. The app rewrites Railway's
  `postgresql://` URL to the async driver automatically; nothing else to
  change.
- *Or* attach a **Volume** mounted at `/app/data` and leave
  `DATABASE_URL` at its SQLite default.

If neither is done, the app logs a loud `ephemeral_database_storage`
warning at startup rather than silently losing data.

**3. Set variables.** In the service's **Variables** tab (never in the
repo):

```
TELEGRAM_BOT_TOKEN        8012345678:AAF...
TELEGRAM_ADMIN_CHAT_IDS   123456789
ANTHROPIC_API_KEY         sk-ant-...
WORDPRESS_BASE_URL        https://threetimesmag.com
WORDPRESS_USERNAME        editor
WORDPRESS_APP_PASSWORD    abcd efgh ijkl mnop qrst uvwx
TIMEZONE                  America/New_York
```

Railway encrypts these and injects them at runtime. **Do not** commit a
`.env` — it is gitignored for this reason.

**4. Verify.** Railway's shell:

```bash
python scripts/doctor.py
```

**Keep replicas at 1.** Telegram allows only one long-polling connection
per bot token; a second replica causes both to fail with
`Conflict: terminated by other getUpdates request`. `railway.json` pins
`numReplicas: 1` — don't raise it.

`PORT` is assigned by Railway and takes precedence over `API_PORT`
automatically. Attaching a public domain is optional — the bot works
without one, since it polls outward rather than receiving webhooks. Only
expose the domain if you want the HTTP API reachable, and note it has no
authentication.

Other container hosts (Render, Fly.io, Heroku) work the same way: same
`Dockerfile`, same `$PORT` handling, same need for a persistent volume or
managed Postgres.

### Local Python

Requires **Python 3.13** (3.11+ works).

```bash
git clone <your-repo-url> newsroom
cd newsroom

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
$EDITOR .env

python -m app.main
```

---

## Configuration

All configuration is environment-driven — see `.env.example` for the full
annotated list. Only `TELEGRAM_BOT_TOKEN` is strictly required to boot;
everything else degrades gracefully with a startup warning.

> **Never commit `.env` or paste credentials into chat, issues, or PRs.**
> `.env` is gitignored. Use a WordPress *Application Password* (revocable,
> scoped) rather than your account password, and set
> `TELEGRAM_ADMIN_CHAT_IDS` so only you can operate the bot.

### Verify your setup

`scripts/doctor.py` validates the whole configuration before you depend on
it — env vars, the live Telegram token, the Anthropic key and model,
WordPress connectivity *and* per-capability permissions, and every RSS
feed:

```bash
python scripts/doctor.py
# or inside Docker:
docker compose run --rm newsroom python scripts/doctor.py
```

```
Environment
  [pass] TELEGRAM_BOT_TOKEN 8012…yF3k (46 chars)
  [pass] TELEGRAM_ADMIN_CHAT_IDS — 1 admin(s) authorized
WordPress
  [pass] Authenticated as 'editor'
  [pass] Permission: publish posts
  [pass] Permission: upload media (featured images)
News feeds
  [pass] hip-hop            25 entries  https://hiphopdx.com/rss
  [warn] fashion            HTTP 404    https://example.com/feed
  21/23 feeds working
```

**Secrets are masked** (`8012…yF3k`), so the output is safe to paste when
asking for help. Exit code is `0` when there are no failures and `1`
otherwise, so it works as a CI or pre-start gate.

Broken feeds are warnings, not failures — the collector skips them at
runtime. Replace them in `config/sources.yaml` and run `/collect`.

### Telegram

1. Message [@BotFather](https://t.me/BotFather) → `/newbot` → copy the token.
2. Message [@userinfobot](https://t.me/userinfobot) to get your numeric chat ID.

```env
TELEGRAM_BOT_TOKEN=123456:ABC-your-bot-token
TELEGRAM_ADMIN_CHAT_IDS=123456789          # comma-separated; first ID gets notifications
```

> **Leaving `TELEGRAM_ADMIN_CHAT_IDS` empty makes the bot open to anyone
> who finds it.** Always set it.

### Anthropic

```env
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-opus-5
RESEARCH_MAX_WEB_SEARCHES=8                # 0 disables live web search
```

Without a key the bot still runs — collection, the draft queue, images,
and publishing work, but research/writing/editing are disabled.

### WordPress

Self-hosted WordPress with the REST API enabled (default) and an
**Application Password**:

*WP Admin → Users → your profile → Application Passwords → Add New*

```env
WORDPRESS_BASE_URL=https://threetimesmag.com
WORDPRESS_USERNAME=editor
WORDPRESS_APP_PASSWORD=xxxx xxxx xxxx xxxx xxxx xxxx
```

Verify from the bot: **⚙ Settings → 🔌 Test WordPress**.

SEO fields are written to post meta using Yoast keys
(`_yoast_wpseo_title`, `_yoast_wpseo_metadesc`) — harmless without Yoast,
picked up automatically with it.

### Images

```env
IMAGE_PROVIDER=placeholder     # or "stability"
STABILITY_API_KEY=
```

- **`placeholder`** (default) — built-in, no API key. Renders a branded
  editorial card with the headline on a category-tinted background.
- **`stability`** — Stability AI generated art. Falls back to
  `placeholder` if the key is missing.

### Database

```env
DATABASE_URL=sqlite+aiosqlite:///./data/newsroom.db
```

To move to PostgreSQL (`asyncpg` is already installed), start the bundled
service with `docker compose --profile postgres up -d` and set:

```env
DATABASE_URL=postgresql+asyncpg://newsroom:newsroom@postgres:5432/newsroom
```

No code changes — the models and repositories are backend-agnostic.

Managed Postgres add-ons (Railway, Render, Heroku) inject `DATABASE_URL`
as `postgres://…` or `postgresql://…`, which the async engine rejects.
The app rewrites those to `postgresql+asyncpg://` at load time, so a
linked database works with no manual edit.

---

## Using the bot

### Main menu

Send `/start`:

| | |
|---|---|
| 📰 **Generate Articles** | Pick a category (or the top-ranked story across all) → research → write → draft |
| 🔎 **Research Topic** | Full research report delivered in-chat |
| 📚 **Draft Queue** | Paginated list of all active articles |
| 📝 **Edit Draft** | How-to for conversational editing |
| 🖼 **Generate Images** | Illustration, infographic, or your own upload |
| 🚀 **Publish** | Approved / scheduled / published articles |
| 📅 **Schedule** | Three daily slots + automation toggles |
| 📂 **Categories** | Enable/disable coverage areas |
| 📊 **Analytics** | Newsroom statistics |
| ⚙ **Settings** | Length, style, tone, automation, provider, WP test |

### Commands

```
/start, /menu        main menu
/help                workflow guide
/research <topic>    e.g. /research Atlanta housing
                          /research Kendrick Lamar
                          /research AI journalism
                          /research Black-owned businesses
/write <brief>       e.g. /write horror story
                          /write short story about Atlanta
                          /write poetry
                          /write film review
                          /write opinion piece
                          /write investigative feature
/collect             fetch all news feeds now
/sources             list every feed with its status
/addfeed <cat> <url> add a feed (validated before saving)
/removefeed <url>    disable a feed
/stats               analytics summary
/cancel              cancel a pending input
```

### Where drafts live

Generated articles stay **in the bot** (📚 Draft Queue) until you send
them onward — nothing reaches WordPress automatically. Three ways out:

| Button | Result |
|---|---|
| 📤 **To WordPress** | Saves it as a WordPress **draft** to finish in the WP editor. Not live. |
| 🚀 **Publish** | Pushes and publishes immediately. |
| 📅 **Schedule** | Publishes at a time you choose. |

✅ Approve only marks a draft ready for review — it does not send anything.

### Managing feeds without a redeploy

`config/sources.yaml` seeds the initial list, but on a container host that
file is baked into the image. Manage feeds from Telegram instead:

```
/sources
/addfeed hip-hop https://example.com/feed/
/removefeed https://example.com/feed/
```

`/addfeed` fetches and parses the URL before saving, so a bad link is
rejected immediately with the reason. Feeds added this way are marked
runtime-owned and survive restarts — the startup reconciliation against
`sources.yaml` only touches feeds that came from the file.

### Editorial workflow

1. **📰 Generate Articles** → pick a category. The bot researches the
   top-ranked unused story, writes the feature, and saves it as a draft.
   You get a notification when it's ready (a few minutes).
2. **📚 Draft Queue** → open the draft. Each shows title, category, word
   count, estimated reading time, and status.
3. Act on it with the inline buttons:

   | Button | Effect |
   |---|---|
   | 📖 Read | Full article text in-chat |
   | ✏️ Edit | Apply a natural-language instruction |
   | 🔄 Rewrite | Same, framed for larger rewrites |
   | ✨ Improve | One-tap polish (prose, structure, SEO) |
   | 🖼 Image | Illustration / infographic / upload |
   | 📣 Social | Generate captions early |
   | ✅ Approve | Mark ready to publish |
   | 🗑 Delete | Removes local draft + WordPress draft (with confirmation) |
   | 📋 Duplicate | Fork the draft for an alternate angle |
   | 📅 Schedule | Publish at a UTC time you specify |
   | 🚀 Publish | Push live now |

4. **Publishing** pushes to WordPress with categories, tags, SEO metadata,
   and the featured image, then generates social captions automatically.

Every edit snapshots the previous version to the `revisions` table, and
WordPress revision history is available via
`WordPressClient.get_revisions()`.

### Natural-language editing

Press ✏️ **Edit** on any draft and type an instruction:

```
Make the article more conversational.
Reduce to 1700 words.
Expand the history section.
Improve SEO.
Rewrite the introduction.
Focus more on Atlanta.
Change the tone to investigative.
Add more statistics.
```

The editor preserves factual accuracy and attribution, keeps the section
structure unless told otherwise, and refreshes SEO fields only when the
edit makes them stale.

---

## News sources

Feeds live in `config/sources.yaml` — 13 categories, ~23 feeds shipped:

Hip-Hop · Atlanta News · Music · Entertainment · Film · Fashion ·
Photography · Literature · Art · Black Culture · Technology · Business ·
Creative Writing

```yaml
categories:
  - slug: hip-hop
    name: Hip-Hop
    keywords: [rap, hip-hop, mixtape, producer, album]   # drives relevance ranking
    feeds:
      - https://hiphopdx.com/rss
      - https://allhiphop.com/feed/
```

Edit the file and restart (or run `/collect`). The collector syncs
additively: new feeds are added, removed feeds are disabled without losing
their historical stories. Toggle whole categories on/off from
**📂 Categories** without editing the file.

**Ranking:** title keyword matches score 2.0, summary matches 1.0, plus a
recency bonus decaying to zero over 48 hours.

**Deduplication:** URLs are canonicalized (tracking params stripped, case
and trailing slashes normalized) and titles normalized, so syndicated
copies of the same story collapse to a single entry.

---

## Automation & scheduling

Three articles per day by default:

| Slot | Default | Configurable |
|---|---|---|
| 🌅 Morning | 08:00 | 📅 Schedule → Morning |
| 🌤 Afternoon | 13:00 | 📅 Schedule → Afternoon |
| 🌙 Evening | 18:30 | 📅 Schedule → Evening |

Times are in `TIMEZONE` (default `America/New_York`) and take effect
immediately — the scheduler re-registers jobs on the fly, no restart.

News collection runs five times daily (06:15, 10:15, 14:15, 18:15, 22:15).
A minutely job publishes locally-scheduled articles that have come due.

Automation toggles (📅 Schedule, or ⚙ Settings):

- **Auto-collect** — scheduled feed fetching
- **Auto-generate** — the three daily articles
- **Auto-publish** — publish generated articles without review
  (**off by default** — drafts wait for your approval)

Each automated run researches, writes, generates a featured illustration,
saves the draft, and notifies you.

---

## HTTP API

FastAPI on `API_PORT` (default `8080`) — interactive docs at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Health + subsystem status |
| `GET` | `/analytics` | Full analytics summary |
| `GET` | `/articles?status=&limit=` | List articles |
| `GET` | `/articles/{id}` | Full article incl. body, SEO, captions |
| `GET` | `/stories?limit=` | Top-ranked unused stories |
| `GET` | `/research?limit=` | Recent research reports |
| `POST` | `/collect` | Trigger news collection |
| `POST` | `/research` | `{"topic": "..."}` |
| `POST` | `/articles/generate` | `{"topic": "...", "category": "..."}` |
| `POST` | `/articles/{id}/publish` | Publish now |

```bash
curl localhost:8080/health
curl localhost:8080/analytics
curl -X POST localhost:8080/research -H 'content-type: application/json' \
     -d '{"topic":"Atlanta housing"}'
```

> The API has no authentication — bind it to localhost or put it behind a
> reverse proxy with auth before exposing it publicly.

---

## Development

```bash
pip install -r requirements-dev.txt

pytest -q            # 33 tests
ruff check app tests
```

Tests cover text utilities, deduplication, relevance ranking, all
repositories (against in-memory SQLite), and the publisher (against a fake
WordPress client) — no network or API keys required.

---

## Extending the system

| To add… | Do this |
|---|---|
| **A news category** | Add an entry to `config/sources.yaml` and restart. |
| **An image backend** | Subclass `ImageProvider` in `app/services/images/`, register it in `build_image_provider()`. |
| **A menu section** | Add a button in `keyboards.main_menu()`, a branch in `menu.on_menu`, and a handler module under `app/bot/handlers/`. |
| **A social platform** | Extend `SOCIAL_SCHEMA` and the `SOCIAL_SYSTEM` prompt in `app/services/ai/social.py`. |
| **Automatic social posting** | Captions are stored on each article — add a posting service and call it from `Publisher.publish_now()`. Toggle via `automation.social_captions`. |
| **A scheduled job** | Register it in `NewsroomScheduler._schedule_all()`. |
| **A different LLM prompt** | Prompts are module-level constants in `app/services/ai/*.py`. |
| **PostgreSQL** | See [Database](#database) — one env var. |

---

## Troubleshooting

**Bot doesn't respond**
Check `docker compose logs -f newsroom`. Verify `TELEGRAM_BOT_TOKEN`. If
you get "⛔ This bot is private", add your chat ID to
`TELEGRAM_ADMIN_CHAT_IDS`.

**`Conflict: terminated by other getUpdates request`**
Two processes are polling with the same token. Scale to one replica, stop
any local instance still running, and don't share a token between staging
and production — use a second bot from @BotFather instead.

**Drafts disappeared after a deploy**
The database was on an ephemeral filesystem. Check the logs for
`ephemeral_database_storage` at startup, then attach a persistent volume
or a managed Postgres — see [Railway](#railway).

**"AI features are disabled"**
`ANTHROPIC_API_KEY` isn't set. Add it and restart.

**Publishing fails**
Run ⚙ Settings → 🔌 Test WordPress — it names the cause. Common ones: the
Application Password was revoked, the username is an email address rather
than the login name, or `WORDPRESS_BASE_URL` includes a trailing path (it
should be the site root, not `/wp-json`).

**`Just a moment...` / Cloudflare bot challenge**
A CDN or firewall answered instead of WordPress, so the request never
reached the REST API — your credentials aren't the problem.

The client handles the common case itself: WAF rules are nearly always
written against the `/wp-json/` **path**, and WordPress serves the same
API at `/?rest_route=/wp/v2/...`. On a block it retries once via that
form and sticks with it if it works — so on hosts that bundle a CDN
(Bluehost, GoDaddy) where you have no WAF controls, publishing keeps
working with no configuration at all. 🔌 Test WordPress reports when the
fallback is in use.

If both routes are blocked, the rule isn't path-specific and you'll need
to change it. For Cloudflare, add a rule that **skips** Bot Fight Mode and
Browser Integrity Check for `/wp-json/*` (Security → WAF → Tools, or a
Configuration Rule); disabling "Under Attack" mode also clears it.
Wordfence, Sucuri, and mod_security blocks are detected and explained the
same way.

Turning Cloudflare off entirely also works but costs you CDN caching and
DDoS protection — prefer the targeted fix.

**No stories to generate from**
Run `python scripts/doctor.py` to see which feeds are reachable, then
`/collect`. If collection returns 0, either the feeds are unreachable or
all recent stories are already used (`top_unused` looks back 72 hours).
Per-feed errors are also stored in `sources.last_error`.

**A feed returns 403 or 404**
Some outlets change or gate their RSS paths. Replace the URL in
`config/sources.yaml` (a category can have any number of feeds, or none)
and re-run the doctor. Broken feeds never block the others.

**Article generation takes minutes**
Expected — research runs multiple web searches and the writer produces
2000+ words. The bot stays responsive; you'll be notified when the draft
lands.

**Generated images look plain**
The default `placeholder` provider is intentionally simple and
dependency-free. Set `IMAGE_PROVIDER=stability` with a `STABILITY_API_KEY`
for AI-generated art.

---

## License

Proprietary — Three Times Magazine.
