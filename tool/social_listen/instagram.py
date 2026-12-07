"""Instagram. Logged out: a profile's latest posts, posts found by keyword through web search, each
post's caption, likes, top-level comments and the spoken text of Reels. A login adds hashtag pages
and comment replies.

Measured 07/12/2026 (logged-out comments, see meta_public): the logged-out GraphQL comments query
returned 187 of a post's 311 comments and 92 of another's 248 (top-level only, no replies).

Measured 07/12/2026:
- Logged out, a profile page lists its latest 12 posts; a post page shows caption, likes and the
  number of comments, never the comments ("Unauthorized logged out query"); hashtag pages and
  web_profile_info redirect to login; yt-dlp logged out returns 0 comments.
- yt-dlp reads post metadata (caption, likes, comment count, date) logged out, and downloads
  Reels, which local Whisper transcribes.
- `login` opens a visible stealth browser on a persistent profile for a one-time manual login with
  a SECONDARY account (automated reading may get an account blocked). After that, `comments` and
  `--tag` reuse the session. That path was built without a logged-in test: check its counts.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from . import meta_public, transcribe
from .common import INSTAGRAM_PROFILE, Record, Writer, browser, iso, log


def logged_in() -> bool:
    """True when the saved profile holds an Instagram session cookie (the cookie file alone appears as
    soon as the login window opens, even if nobody logged in)."""
    db = INSTAGRAM_PROFILE / "cookies.sqlite"
    if not db.exists():
        return False
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "c.sqlite"  # the browser may hold a lock on the original
        try:
            shutil.copy(db, copy)
            wal = db.with_name(db.name + "-wal")  # a fresh login may still sit in the write-ahead log
            if wal.exists():
                shutil.copy(wal, copy.with_name(copy.name + "-wal"))
            con = sqlite3.connect(copy)
            row = con.execute(
                "select 1 from moz_cookies where name = 'sessionid' and host like '%instagram.com' "
                "and (expiry = 0 or expiry > strftime('%s','now') or expiry > strftime('%s','now') * 1000) limit 1"
            ).fetchone()
            con.close()
        except (sqlite3.Error, OSError):
            return False
    return row is not None


def login() -> None:
    with browser("en-US", headless=False, profile=INSTAGRAM_PROFILE) as page:
        page.goto("https://www.instagram.com/accounts/login/")
        log("Log in with a secondary account, then close the window when the feed shows.")
        page.wait_for_event("close", timeout=0)


def post_meta(url: str) -> dict:
    try:
        out = subprocess.run(
            [
                sys.executable,
                "-m",
                "yt_dlp",
                "-q",
                "--no-warnings",
                "--skip-download",
                "--dump-single-json",
                "--ignore-errors",
                "--",
                url,
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except subprocess.TimeoutExpired:
        return {}
    try:
        return json.loads(out.stdout or "null") or {}
    except json.JSONDecodeError:
        return {}


OG_RE = re.compile(r'^([\d.,]+[KM]?) likes?, ([\d.,]+[KM]?) comments? - ([\w.]+) on ([^:]+): "(.*)"\.?$', re.S)


def _count(v: str | None) -> int | None:
    if not v:
        return None
    mult = {"K": 1_000, "M": 1_000_000}.get(v[-1], 1)
    try:
        return int(float(v.rstrip("KM").replace(",", "")) * mult)
    except ValueError:
        return None


def meta_from_page(page, url: str) -> dict:
    """Image posts have no video, so yt-dlp returns nothing; the post page's description tag has
    likes, comments, author, date and caption ("18K likes, 311 comments - natgeo on October 20, 2026: ...")."""
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    desc = page.get_attribute('meta[name="description"]', "content") or ""
    m = OG_RE.match(desc.strip())
    if not m:
        return {"description": desc}
    return {
        "like_count": _count(m.group(1)),
        "comment_count": _count(m.group(2)),
        "channel": m.group(3),
        "date_text": m.group(4),
        "description": m.group(5),
        "id": url.rstrip("/").rsplit("/", 1)[1],
    }


def profile_posts(page, handle: str, limit: int) -> list[str]:
    page.goto(f"https://www.instagram.com/{handle.lstrip('@')}/", wait_until="domcontentloaded")
    page.wait_for_timeout(7000)
    return _grid(page, limit)


def hashtag_posts(page, tag: str, limit: int) -> list[str]:
    page.goto(f"https://www.instagram.com/explore/tags/{tag.lstrip('#')}/", wait_until="domcontentloaded")
    page.wait_for_timeout(7000)
    if "/accounts/login" in page.url:
        raise RuntimeError("Instagram hashtags need a login: run `social-listen instagram-login` first")
    return _grid(page, limit)


def _grid(page, limit: int) -> list[str]:
    found: list[str] = []
    for _ in range(max(1, limit // 9) + 2):
        for h in page.eval_on_selector_all("a[href*='/p/'], a[href*='/reel/']", "els => els.map(e => e.getAttribute('href'))"):
            m = re.search(r"/(p|reel)/([A-Za-z0-9_-]+)", h or "")
            if m:
                u = f"https://www.instagram.com/{m.group(1)}/{m.group(2)}/"
                if u not in found:
                    found.append(u)
        if len(found) >= limit:
            break
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(2000)
    return found[:limit]


def _comments_logged_in(page, url: str, limit: int) -> list[dict]:
    """Comments from a post page in a logged-in session, read from the GraphQL answers the page receives."""
    got: dict[str, dict] = {}

    def on_response(r):
        if "graphql" not in r.url and "/comments" not in r.url:
            return
        try:
            body = r.json()
        except Exception:
            return
        stack = [body]
        while stack:
            x = stack.pop()
            if isinstance(x, dict):
                if "text" in x and ("pk" in x or "id" in x) and ("created_at" in x or "user" in x):
                    cid = str(x.get("pk") or x.get("id"))
                    got[cid] = {
                        "id": cid,
                        "text": x.get("text"),
                        "created": x.get("created_at"),
                        "likes": x.get("comment_like_count") or x.get("like_count"),
                        "author": (x.get("user") or {}).get("username"),
                    }
                stack.extend(x.values())
            elif isinstance(x, list):
                stack.extend(x)

    page.on("response", on_response)
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(6000)
    for _ in range(30):
        if len(got) >= limit:
            break
        page.mouse.wheel(0, 2500)
        page.wait_for_timeout(1200)
        more = page.locator("svg[aria-label*='Carregar mais'], svg[aria-label*='Load more']")
        if more.count():
            try:
                more.first.click(timeout=2000)
            except Exception:
                pass
    page.remove_listener("response", on_response)
    return list(got.values())[:limit]


def write_post(w: Writer, url: str, community: str | None, whisper: bool, page=None, comments: int = 0) -> None:
    meta = post_meta(url) or {}
    if not meta.get("description") and page is not None:
        meta = meta_from_page(page, url)
    is_video = "/reel/" in url or meta.get("duration") or any(e and e.get("duration") for e in meta.get("entries") or [])
    transcript, via = "", "yt-dlp"
    if is_video and whisper and transcribe.available():
        transcript, via = transcribe.transcribe_url(url), "yt-dlp+whisper"
    w.write(
        Record(
            "instagram",
            "post",
            url,
            text=meta.get("description") or "",
            id=meta.get("id"),
            thread_url=url,
            thread_title=(meta.get("description") or "")[:120],
            author=meta.get("channel"),
            created=iso(meta.get("timestamp")) or meta.get("date_text"),
            score=meta.get("like_count"),
            replies=meta.get("comment_count"),
            views=meta.get("view_count"),
            transcript=transcript or None,
            community=community,
            via=via,
        )
    )
    n = 0
    found, via_c = [], "browser-logged-in"
    if comments and page is not None and logged_in():
        found = _comments_logged_in(page, url, comments)
    if comments and not found:
        found, via_c = meta_public.instagram_comments_logged_out(page, url, comments), "logged-out-graphql"
    if found:
        for c in found:
            n += 1
            w.write(
                Record(
                    "instagram",
                    "comment",
                    url,
                    text=c["text"] or "",
                    id=c["id"],
                    parent_id=meta.get("id"),
                    thread_url=url,
                    thread_title=(meta.get("description") or "")[:120],
                    author=c.get("author"),
                    created=iso(c.get("created")),
                    score=c.get("likes"),
                    replies=c.get("replies"),
                    community=community,
                    via=via_c,
                )
            )
    log(
        f"  {'reel' if is_video else 'post'} · {meta.get('comment_count')} comments on Instagram, {n} read · "
        f"transcript {len(transcript.split()):4d} words · {(meta.get('description') or '')[:50]!r}"
    )


def collect(
    w: Writer,
    handles: list[str] | None = None,
    tag: str | None = None,
    posts: int = 12,
    comments: int = 0,
    whisper: bool = True,
    query: str | None = None,
) -> None:
    profile = INSTAGRAM_PROFILE if logged_in() else None
    if tag and not profile:
        # hashtag pages need a login; a keyword search through web search finds posts without one
        log("instagram: hashtag pages need `social-listen instagram-login`; finding posts by web search instead")
        query, tag = query or tag.lstrip("#"), None
    if not tag and not handles and not query:
        return
    with browser("en-US", profile=profile) as page:
        targets: list[tuple[str, str]] = []
        if query:
            targets += [(u, query) for u in meta_public.instagram_search(query, posts)]
        if tag:
            targets += [(u, "#" + tag.lstrip("#")) for u in hashtag_posts(page, tag, posts)]
        for h in handles or []:
            targets += [(u, "@" + h.lstrip("@")) for u in profile_posts(page, h, posts)]
        log(f"instagram: {len(targets)} posts")
        for u, community in targets:
            try:
                write_post(w, u, community, whisper, page, comments)
            except Exception as exc:
                log(f"  skipped {u}: {exc}")
