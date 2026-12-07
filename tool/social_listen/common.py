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
# People named inside the text: @handles (X, TikTok, Instagram, Threads, YouTube, Bluesky, Mastodon, forums) and
# Reddit's u/name. Measured 07/12/2026 on the session's own collections: 1 in 5 forum posts and about 1 in 8
# Instagram, Mastodon, X and YouTube texts carried at least one.
MENTION = re.compile(r"(?<![\w.@/])@([A-Za-z0-9_](?:[A-Za-z0-9_.-]{0,62}[A-Za-z0-9_])?)")
REDDIT_USER = re.compile(r"(?<![\w/])(/?u/)([A-Za-z0-9_-]{3,20})\b")
# Keys of `extra` that hold a person's or channel's name.
NAME_KEYS = ("channel", "display_name", "uploader", "username", "screen_name", "handle")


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


DATE_LANGUAGES = ["en", "pt", "es", "fr", "de", "it", "nl", "pl", "ru", "tr", "id", "ja", "ko", "zh", "ar", "hi"]


def normalize_created(value, now: datetime | None = None) -> str | None:
    """One date format for every source: ISO-8601 in UTC where the time is known, YYYY-MM-DD where only the day
    is. Pages that write dates for people ("Yesterday 16:33", "November 8, 2026", "há 2 dias"; 254 of 512 forum
    posts on 07/12/2026) are read with dateparser against the collection time; a timestamp without a zone is
    taken as UTC. None when nothing can be read."""
    s = str(value).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        dt = None
    if dt is not None:
        if re.fullmatch(r"\d{4}-\d\d-\d\d", s):
            return s
        return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(UTC).isoformat()
    warnings.filterwarnings("ignore", module="dateparser")
    import dateparser

    base = (now or datetime.now(UTC)).astimezone().replace(tzinfo=None)  # local wall clock, as pages show it
    # a bounded language list: with all ~200, a string that is not a date took 3.8 s to give up (0.7 s, then
    # instant, with these)
    dt = dateparser.parse(
        s,
        languages=DATE_LANGUAGES,
        settings={
            "RELATIVE_BASE": base,
            "PREFER_DATES_FROM": "past",
            "RETURN_AS_TIMEZONE_AWARE": True,
            "TO_TIMEZONE": "UTC",
        },
    )
    if not dt:
        return None
    if not re.search(r"\d:\d\d|\b(?:hours?|horas?|horas|stunden?|heures?|ore|h|min\w*|sec\w*|seg\w*|s)\b", s, re.I):
        return dt.astimezone().date().isoformat()  # only the day is known: do not invent a time
    return dt.isoformat()


_LANGID = None


def detect_lang(text: str) -> str | None:
    """Two-letter language of a text, or None when unsure. py3langid with normalized probabilities, kept at 0.9+.
    Measured 07/12/2026 on 1,779 records whose source states the language: 1,288 got a language, 99.5% of them
    right (the misses: English read as German); 485, mostly under 40 characters, stayed unknown."""
    global _LANGID
    if len(text.strip()) < 3:
        return None
    if _LANGID is None:
        from py3langid.langid import MODEL_DIR, MODEL_FILE, LanguageIdentifier

        _LANGID = LanguageIdentifier.from_modelpath(MODEL_DIR / MODEL_FILE, norm_probs=True)
    lang, p = _LANGID.classify(text[:2000])
    return lang if p >= 0.9 else None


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


def fold(text: str) -> str:
    """Lowercase without accents, for matching words the way people type them."""
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


TOP_LEVEL = ("post", "video", "article", "review")


class Writer:
    """Appends records to a JSONL file, one line per record, flushed as it goes, and logs each run next to it
    (<file>.runs.json: command, version, options, what each source returned or why it failed, what was left out).

    Unless keep_authors, usernames are pseudonymized: the `author` field, any username inside a URL or an id
    (NAME_IN_URL), @mentions and u/names in the text and name fields of `extra` become a salted hash (see salt()).
    Deleted accounts become null and known bots keep their name, so counts of distinct people stay honest.
    drop_authors removes the pseudonyms too. Text is otherwise not scrubbed, except e-mail addresses everywhere
    and CPFs and phone numbers in complaints and reviews: posts can still mention names.

    Left out, and counted: an item the file already has (same platform, type and id), one dated outside
    after/before (YYYY-MM-DD, inclusive; undated items are kept), and one whose text or thread title has an
    excluded word, with the rest of that thread."""

    def __init__(
        self,
        path: Path,
        keep_authors: bool = False,
        keep_names: str = "",
        *,
        query: str | None = None,
        after: str | None = None,
        before: str | None = None,
        exclude: list[str] | None = None,
        drop_authors: bool = False,
        command: list[str] | None = None,
        options: dict | None = None,
    ):
        self.path = path
        self.keep_authors = keep_authors and not drop_authors
        self.drop_authors = drop_authors
        self.counts: dict[str, int] = {}
        self.fh = None
        self.key = b"" if self.keep_authors else salt()
        # @mentions of what is being searched for (a brand, an app) stay readable: "@nubank" in a query for nubank
        self.keep_names = {x for x in re.findall(r"\w{3,}", keep_names.lower())}
        self.query = query
        self.after, self.before = after, before
        # whole words or phrases, accents ignored: "pie" must not leave out "pieces"
        self.exclude = [re.compile(r"\b" + re.escape(fold(x.strip())) + r"\b") for x in exclude or [] if x.strip()]
        self.excluded_threads: set[str] = set()
        # the same item read twice (a rerun, a video found by search and by hashtag) is written once
        self.seen = self._keys_in_file()
        self.left_out = {"already in the file": 0, "outside the dates": 0, "excluded word": 0}
        self.undated = 0
        self.started = datetime.now(UTC)
        self.run = self.started.strftime("%Y%m%dT%H%M%SZ")
        self.command = command
        self.options = {k: v for k, v in (options or {}).items() if v not in (None, False, [], "")}
        self.sources: list[dict] = []

    @property
    def duplicates(self) -> int:
        return self.left_out["already in the file"]

    def total(self) -> int:
        return sum(self.counts.values())

    def source_done(self, name: str, before: int, error: BaseException | None = None, dup_before: int = 0) -> None:
        """Record what one source added in this run (and why it stopped, if it failed)."""
        entry = {"source": name, "records": self.total() - before}
        if self.duplicates - dup_before:
            entry["already_in_file"] = self.duplicates - dup_before
        if error is not None:
            entry["error"] = f"{type(error).__name__}: {str(error)[:300]}"
        self.sources.append(entry)

    @staticmethod
    def _key(d: dict) -> str:
        return f"{d.get('platform')}|{d.get('type')}|{d.get('id') or d.get('url')}"

    def _keys_in_file(self) -> set[str]:
        if not self.path.exists():
            return set()
        keys = set()
        with self.path.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    keys.add(self._key(json.loads(line)))
                except (ValueError, AttributeError):
                    continue
        return keys

    def _hide(self, name: str | None) -> str | None:
        if name is None or name in GONE:
            return None
        if self.keep_authors or name in BOTS:
            return name
        return pseudonym(name, self.key)

    def _hide_mentions(self, text: str) -> str:
        def at(m: re.Match) -> str:
            name = m.group(1)
            return m.group(0) if any(k in name.lower() for k in self.keep_names) else "@" + (self._hide(name) or "deleted")

        text = MENTION.sub(at, text)
        return REDDIT_USER.sub(lambda m: m.group(1) + (self._hide(m.group(2)) or "deleted"), text)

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

    def _excluded(self, d: dict) -> bool:
        if not self.exclude:
            return False
        if d.get("thread_url") and d["thread_url"] in self.excluded_threads:
            return True
        words = fold(" ".join(str(d.get(k) or "") for k in ("text", "thread_title", "transcript")))
        if any(x.search(words) for x in self.exclude):
            if d["type"] in TOP_LEVEL and d.get("thread_url"):
                self.excluded_threads.add(d["thread_url"])
            return True
        return False

    def _outside_dates(self, created: str | None) -> bool:
        if not (self.after or self.before):
            return False
        if not created:
            return False
        day = created[:10]
        return bool((self.after and day < self.after) or (self.before and day > self.before))

    def write(self, rec: Record) -> None:
        d = asdict(rec)
        d["author"] = None if self.drop_authors else self._hide(d["author"])
        if not self.keep_authors:
            for k in ("url", "thread_url", "id", "parent_id"):
                if d[k]:
                    d[k] = self._scrub_url(d[k])
            for k in ("text", "transcript"):
                if d[k] and (rec.platform in CONTACT_PLATFORMS or "@" in d[k]):
                    d[k] = self._scrub_text(d[k], rec.platform in CONTACT_PLATFORMS)
                if d[k] and ("@" in d[k] or "u/" in d[k]):
                    d[k] = self._hide_mentions(d[k])
            d["extra"] = {k: (self._hide(v) if k in NAME_KEYS and isinstance(v, str) else v) for k, v in d["extra"].items()}
        if d["lang"]:  # one form for every source: "pt", not "pt-BR" here and "pt-br" there
            d["lang"] = str(d["lang"]).replace("_", "-").split("-")[0].lower() or None
        said = d["text"] or d["transcript"] or (d["thread_title"] if d["type"] in TOP_LEVEL else "")
        if not d["lang"] and said:
            d["lang"] = detect_lang(said)
            if d["lang"]:
                d["extra"]["lang_detected"] = True
        now = datetime.now(UTC)
        if d["created"] is not None:
            raw = d["created"]
            d["created"] = normalize_created(raw, now)
            if d["created"] is None or not re.match(r"\d{4}-\d\d-\d\d", str(raw)):
                d["extra"]["created_as_shown"] = raw  # how the page wrote it, when it had to be interpreted
        key = self._key(d)
        reason = (
            "already in the file"
            if key in self.seen
            else "outside the dates"
            if self._outside_dates(d["created"])
            else "excluded word"
            if self._excluded(d)
            else None
        )
        if reason:
            self.left_out[reason] += 1
            return
        self.seen.add(key)
        if (self.after or self.before) and not d["created"]:
            self.undated += 1
        d["query"] = self.query
        d["run"] = self.run
        d["collected_at"] = now.isoformat()
        if self.fh is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.fh = self.path.open("a", encoding="utf-8")
        self.fh.write(json.dumps(d, ensure_ascii=False) + "\n")
        self.fh.flush()
        key = f"{rec.platform}/{rec.type}"
        self.counts[key] = self.counts.get(key, 0) + 1

    def runs_path(self) -> Path:
        return self.path.with_name(self.path.name.removesuffix(".jsonl") + ".runs.json")

    def close(self) -> None:
        if self.fh:
            self.fh.close()
            self.fh = None
        if self.command is None:  # used as a library: no run log
            return
        from . import __version__

        entry = {
            "run": self.run,
            "started": self.started.isoformat(),
            "finished": datetime.now(UTC).isoformat(),
            "version": __version__,
            "command": self.command,
            "query": self.query,
            "options": self.options,
            "records": dict(sorted(self.counts.items())),
            "left_out": {k: v for k, v in self.left_out.items() if v},
            "undated_kept": self.undated if (self.after or self.before) else None,
            "sources": self.sources,
            "system": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}",
        }
        f = self.runs_path()
        try:
            runs = json.loads(f.read_text()) if f.exists() else []
        except ValueError:
            runs = []
        runs.append({k: v for k, v in entry.items() if v not in (None, {}, [])})
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(runs, ensure_ascii=False, indent=1) + "\n")

    def summary(self) -> str:
        parts = [f"{k}: {v}" for k, v in sorted(self.counts.items())]
        out = [f"{self.total()} records ({', '.join(parts) or 'none'}) -> {self.path}"]
        left = [f"{v} {k}" for k, v in self.left_out.items() if v]
        if left:
            out.append("left out: " + ", ".join(left))
        empty = [
            x["source"] + (f" ({x['error']})" if "error" in x else "")
            for x in self.sources
            if not x["records"] and not x.get("already_in_file")
        ]
        if empty and len(self.sources) > 1:
            out.append("nothing from: " + "; ".join(empty))
        return "\n".join(out)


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
