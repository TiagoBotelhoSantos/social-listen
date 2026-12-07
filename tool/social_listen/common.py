"""Shared pieces: the stealth browser, the record schema and the JSONL writer."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import secrets
import sys
import warnings
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

HOME = Path.home() / ".social-listen"
INSTAGRAM_PROFILE = HOME / "instagram-profile"
BOTS = {"AutoModerator"}
GONE = {"[deleted]", "[removed]", ""}
HANDLE_IN_URL = re.compile(r"/@([^/?#]+)")
# Where else a username sits inside a URL or an id, by site. Group 1 is the name to pseudonymize.
NAME_IN_URL = [
    HANDLE_IN_URL,  # tiktok, threads, youtube, mastodon (/@user@host)
    re.compile(r"bsky\.app/profile/([^/?#]+)"),
    re.compile(r"at://(did:[^/?#]+)"),  # Bluesky post ids carry the author's DID
    re.compile(r"/users/([^/?#]+)/statuses"),  # Mastodon status URIs
    re.compile(r"(?:x|twitter)\.com/(?!i/)([^/?#]+)/status"),
]
# Contact data people type into complaints and reviews: e-mail addresses, Brazilian CPFs and phone numbers.
CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.-]+"
    r"|\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"
    r"|(?:\+?55\s?)?\(?\b\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b"
)
CONTACT_PLATFORMS = {"reclameaqui", "googleplay", "appstore", "trustpilot"}


def private_dir(path: Path) -> Path:
    """Create a directory only the current user can read (sessions and the hashing salt live here)."""
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def salt() -> bytes:
    """Per-install secret mixed into author hashes, so a hash cannot be reversed by hashing a list of
    known usernames, and two people's datasets cannot be joined on it."""
    f = HOME / "salt"
    value = f.read_text().strip() if f.exists() else ""
    if not value:
        private_dir(HOME)
        value = secrets.token_hex(16)
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(value)
    return value.encode()


def pseudonym(name: str, key: bytes) -> str:
    return "anon-" + hashlib.sha256(key + name.encode()).hexdigest()[:10]


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "run"


def iso(ts) -> str | None:
    """Epoch seconds, epoch string or ISO string -> ISO-8601 UTC."""
    if ts in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(int(float(ts)), UTC).isoformat()
    except (TypeError, ValueError):
        return str(ts)


@dataclass
class Record:
    """One unit of speech: a post, a comment or a video. Same shape on every platform."""

    platform: str  # reddit | tiktok | instagram
    type: str  # post | comment | video
    url: str
    text: str = ""
    id: str | None = None
    parent_id: str | None = None
    thread_url: str | None = None
    thread_title: str | None = None
    author: str | None = None
    created: str | None = None
    score: int | None = None  # upvotes or likes
    replies: int | None = None
    views: int | None = None
    transcript: str | None = None
    lang: str | None = None
    community: str | None = None  # subreddit, hashtag or profile
    via: str = ""  # how it was read: browser | arctic-shift | yt-dlp | whisper
    extra: dict = field(default_factory=dict)


class Writer:
    """Appends records to a JSONL file, one line per record, flushed as it goes.

    Unless keep_authors, usernames are pseudonymized: the `author` field and any username inside a URL or an
    id (NAME_IN_URL) become a salted hash (see salt()). Deleted accounts become null and known bots keep their
    name, so counts of distinct people stay honest. Text is not scrubbed, except e-mail addresses everywhere
    and CPFs and phone numbers in complaints and reviews: posts can still mention names."""

    def __init__(self, path: Path, keep_authors: bool = False):
        self.path = path
        self.keep_authors = keep_authors
        self.counts: dict[str, int] = {}
        self.fh = None
        self.key = b"" if keep_authors else salt()

    def _hide(self, name: str | None) -> str | None:
        if name is None or name in GONE:
            return None
        if self.keep_authors or name in BOTS:
            return name
        return pseudonym(name, self.key)

    def _scrub_url(self, value: str) -> str:
        for pattern in NAME_IN_URL:
            value = pattern.sub(
                lambda m: (
                    m.group(0)[: m.start(1) - m.start(0)]
                    + (self._hide(m.group(1)) or "deleted")
                    + m.group(0)[m.end(1) - m.start(0) :]
                ),
                value,
            )
        return value

    @staticmethod
    def _scrub_text(text: str, contacts: bool) -> str:
        if contacts:
            return CONTACT.sub("[removed]", text)
        return re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+\.[a-z]{2,}|[\w.+-]+@[\w-]+\.[a-z]{2,}", "[removed]", text)

    def write(self, rec: Record) -> None:
        d = asdict(rec)
        d["author"] = self._hide(d["author"])
        if not self.keep_authors:
            for k in ("url", "thread_url", "id", "parent_id"):
                if d[k]:
                    d[k] = self._scrub_url(d[k])
            for k in ("text", "transcript"):
                if d[k] and (rec.platform in CONTACT_PLATFORMS or "@" in d[k]):
                    d[k] = self._scrub_text(d[k], rec.platform in CONTACT_PLATFORMS)
        d["collected_at"] = datetime.now(UTC).isoformat()
        if self.fh is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.fh = self.path.open("a", encoding="utf-8")
        self.fh.write(json.dumps(d, ensure_ascii=False) + "\n")
        self.fh.flush()
        key = f"{rec.platform}/{rec.type}"
        self.counts[key] = self.counts.get(key, 0) + 1

    def close(self) -> None:
        if self.fh:
            self.fh.close()

    def summary(self) -> str:
        parts = [f"{k}: {v}" for k, v in sorted(self.counts.items())]
        return f"{sum(self.counts.values())} records ({', '.join(parts) or 'none'}) -> {self.path}"


@contextmanager
def browser(locale: str = "en-US", headless: bool = True, profile: Path | None = None):
    """Camoufox (stealth Firefox). Yields a page. With profile, the session persists (logins)."""
    warnings.filterwarnings("ignore")
    from camoufox.sync_api import Camoufox

    host_os = {"Darwin": "macos", "Windows": "windows"}.get(platform.system(), "linux")
    opts = dict(headless=headless, humanize=True, geoip=True, locale=locale, os=host_os)
    if profile:
        private_dir(profile)
        opts.update(persistent_context=True, user_data_dir=str(profile))
    with Camoufox(**opts) as b:
        if profile:
            page = b.pages[0] if b.pages else b.new_page()
        else:
            page = b.new_page()
        yield page
