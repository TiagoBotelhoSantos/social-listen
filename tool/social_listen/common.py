"""Shared pieces: the stealth browser, the record schema and the JSONL writer."""
from __future__ import annotations

import hashlib
import json
import re
import sys
import warnings
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home() / ".social-listen"
INSTAGRAM_PROFILE = HOME / "instagram-profile"


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "run"


def iso(ts) -> str | None:
    """Epoch seconds, epoch string or ISO string -> ISO-8601 UTC."""
    if ts in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(int(float(ts)), timezone.utc).isoformat()
    except (TypeError, ValueError):
        return str(ts)


@dataclass
class Record:
    """One unit of speech: a post, a comment or a video. Same shape on every platform."""
    platform: str                 # reddit | tiktok | instagram
    type: str                     # post | comment | video
    url: str
    text: str = ""
    id: str | None = None
    parent_id: str | None = None
    thread_url: str | None = None
    thread_title: str | None = None
    author: str | None = None
    created: str | None = None
    score: int | None = None      # upvotes or likes
    replies: int | None = None
    views: int | None = None
    transcript: str | None = None
    lang: str | None = None
    community: str | None = None  # subreddit, hashtag or profile
    via: str = ""                 # how it was read: browser | arctic-shift | yt-dlp | whisper
    extra: dict = field(default_factory=dict)


class Writer:
    """Appends records to a JSONL file. Authors are replaced by a short hash unless keep_authors."""

    def __init__(self, path: Path, keep_authors: bool = False):
        self.path = path
        self.keep_authors = keep_authors
        self.counts: dict[str, int] = {}
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = path.open("a", encoding="utf-8")

    def write(self, rec: Record) -> None:
        d = asdict(rec)
        if d["author"] and not self.keep_authors:
            d["author"] = "anon-" + hashlib.sha256(d["author"].encode()).hexdigest()[:10]
        d["collected_at"] = datetime.now(timezone.utc).isoformat()
        self.fh.write(json.dumps(d, ensure_ascii=False) + "\n")
        key = f"{rec.platform}/{rec.type}"
        self.counts[key] = self.counts.get(key, 0) + 1

    def close(self) -> None:
        self.fh.close()

    def summary(self) -> str:
        parts = [f"{k}: {v}" for k, v in sorted(self.counts.items())]
        return f"{sum(self.counts.values())} records ({', '.join(parts) or 'none'}) -> {self.path}"


@contextmanager
def browser(locale: str = "en-US", headless: bool = True, profile: Path | None = None):
    """Camoufox (stealth Firefox). Yields a page. With profile, the session persists (logins)."""
    warnings.filterwarnings("ignore")
    from camoufox.sync_api import Camoufox

    opts = dict(headless=headless, humanize=True, geoip=True, locale=locale, os="macos")
    if profile:
        profile.mkdir(parents=True, exist_ok=True)
        opts.update(persistent_context=True, user_data_dir=str(profile))
    with Camoufox(**opts) as b:
        if profile:
            page = b.pages[0] if b.pages else b.new_page()
        else:
            page = b.new_page()
        yield page
