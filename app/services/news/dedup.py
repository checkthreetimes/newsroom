"""Story deduplication.

A story is considered a duplicate when either its canonical URL or its
normalized title has been seen before. Normalization strips punctuation,
case, and tracking query parameters so syndicated copies of the same
story collapse to one hash.
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid", "ref"}


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [
        (k, v) for k, v in parse_qsl(parts.query) if k.lower() not in _TRACKING_PARAMS
    ]
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), "")
    )


def normalized_title(title: str) -> str:
    title = re.sub(r"[^\w\s]", "", title.lower())
    return re.sub(r"\s+", " ", title).strip()


def story_hash(title: str, url: str) -> str:
    """Stable dedup hash combining normalized title and canonical URL host+path."""
    parts = urlsplit(canonical_url(url))
    basis = f"{normalized_title(title)}|{parts.netloc}{parts.path}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def title_hash(title: str) -> str:
    """Hash of the normalized title alone — catches cross-outlet duplicates."""
    return hashlib.sha256(normalized_title(title).encode("utf-8")).hexdigest()
