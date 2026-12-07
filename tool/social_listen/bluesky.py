"""Bluesky: public AppView search, threads and author feeds. No account, no key.

Measured 07/12/2026 (Brazilian residential IP):
- https://public.api.bsky.app answers 403 (HTML "Forbidden") to every request, with or without a browser
  User-Agent. https://api.bsky.app serves the same XRPC methods logged out (200), so that is the host used.
- app.bsky.feed.searchPosts works without auth: q, limit (max 100), sort=top|latest, lang, since, until.
  Page 1 answers 200 (99-100 posts, hitsTotal capped at 10000), but ANY request with the returned `cursor`
  answers 403 "Request forbidden by administrative rules" (HTML). So deep results come from sliding the
  `until`/`since` time window instead of the cursor: "menopause" sort=latest gave 99 posts per window and
  250+ across windows, sort=top gave 100 per 14-day window.
- app.bsky.feed.getPostThread returns the reply tree (depth up to 1000); posts with replyCount 0 are skipped
  so no call is wasted. app.bsky.feed.getAuthorFeed pages with a cursor, 100 per page.
- Every post carries likeCount, repostCount, replyCount, quoteCount, langs and the author handle.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

from . import __version__
from .common import Record, Writer, iso, log

API = "https://api.bsky.app/xrpc"
UA = f"social-listen/{__version__} (research tool)"
POST_URL = re.compile(r"bsky\.app/profile/([^/?#]+)/post/([A-Za-z0-9]+)")
PAGE_PAUSE = 0.6
MAX_PAGES = 60
MAX_WINDOWS = 30
WINDOW = timedelta(days=14)


def xrpc(method: str, params: dict, tries: int = 4):
    """GET an XRPC method. Retries on 429/5xx with backoff; returns None when it still fails."""
    url = f"{API}/{method}?{urllib.parse.urlencode(params, doseq=True)}"
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                log(f"  bluesky {method}: HTTP {exc.code}")
                return None
            wait = int(exc.headers.get("Retry-After") or 0) or 3 * (i + 1)
            log(f"  bluesky {method}: HTTP {exc.code}, waiting {wait}s")
            time.sleep(min(wait, 60))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            log(f"  bluesky {method}: {exc} (try {i + 1}/{tries})")
            time.sleep(2 * (i + 1))
    return None


def web_url(post: dict) -> str:
    rkey = post["uri"].rsplit("/", 1)[-1]
    return f"https://bsky.app/profile/{post['author']['handle']}/post/{rkey}"


def shape(post: dict, kind: str = "post", thread: dict | None = None) -> Record:
    """One AppView postView -> Record. `thread` is the root post's dict, for comments."""
    rec = post.get("record") or {}
    langs = rec.get("langs") or []
    reply = rec.get("reply") or {}
    extra = {"reposts": post.get("repostCount"), "quotes": post.get("quoteCount"), "cid": post.get("cid")}
    return Record(
        "bluesky",
        kind,
        web_url(post),
        text=rec.get("text") or "",
        id=post["uri"],
        parent_id=(reply.get("parent") or {}).get("uri") if kind == "comment" else None,
        thread_url=web_url(thread) if thread else None,
        thread_title=None,
        author=post["author"]["handle"],
        created=rec.get("createdAt") and iso(rec["createdAt"]),
        score=post.get("likeCount"),
        replies=post.get("replyCount"),
        lang=langs[0] if langs else None,
        via="public-api",
        extra={k: v for k, v in extra.items() if v is not None},
    )


def walk_replies(node: dict, root: dict, out: list[dict], cap: int) -> None:
    """Depth-first over thread.replies; skips blocked/not-found nodes (they have no `post`)."""
    for child in node.get("replies") or []:
        if len(out) >= cap:
            return
        post = child.get("post")
        if not post:
            continue
        out.append(post)
        walk_replies(child, root, out, cap)


def write_comments(w: Writer, post: dict, cap: int) -> int:
    if cap <= 0 or not post.get("replyCount"):
        return 0
    data = xrpc("app.bsky.feed.getPostThread", {"uri": post["uri"], "depth": 20, "parentHeight": 0})
    if not data:
        return 0
    found: list[dict] = []
    walk_replies(data.get("thread") or {}, post, found, cap)
    for c in found:
        w.write(shape(c, "comment", thread=post))
    return len(found)


def write_post(w: Writer, post: dict, comments: int) -> None:
    w.write(shape(post))
    n = write_comments(w, post, comments)
    log(f"  {web_url(post)}  likes {post.get('likeCount', 0)}  replies {post.get('replyCount', 0)}  comments read {n}")


def _paged(method: str, params: dict, key: str, limit: int):
    """Yield items from a cursor-paged XRPC list until `limit` items, no cursor or MAX_PAGES."""
    cursor = None
    got = 0
    for _ in range(MAX_PAGES):
        p = dict(params, limit=min(100, limit - got))
        if cursor:
            p["cursor"] = cursor
        data = xrpc(method, p)
        if not data:
            return
        for item in data.get(key) or []:
            yield item
            got += 1
            if got >= limit:
                return
        cursor = data.get("cursor")
        if not cursor:
            return
        time.sleep(PAGE_PAUSE)


def _stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def search_windows(params: dict, limit: int, sort: str):
    """searchPosts refuses its own cursor (403), so page by time: `latest` slides `until` back to the oldest
    post of the previous page; `top` asks for one 14-day window at a time going back, up to a year."""
    seen: set[str] = set()
    until = datetime.now(UTC)
    for _ in range(MAX_WINDOWS):
        p = dict(params, limit=min(100, limit - len(seen)), until=_stamp(until))
        if sort == "top":
            p["since"] = _stamp(until - WINDOW)
        data = xrpc("app.bsky.feed.searchPosts", p)
        posts = (data or {}).get("posts") or []
        fresh = [x for x in posts if x["uri"] not in seen]
        if sort == "latest" and not fresh:
            return
        for post in fresh:
            seen.add(post["uri"])
            yield post
            if len(seen) >= limit:
                return
        if sort == "top":
            until -= WINDOW
        else:
            oldest = min(datetime.fromisoformat(x["record"]["createdAt"]) for x in posts)
            until = oldest - timedelta(milliseconds=1)
        time.sleep(PAGE_PAUSE)


def collect(w: Writer, query: str, limit: int = 10, comments: int = 100, sort: str = "top", lang: str | None = None) -> None:
    """Search posts (sort top|latest, optional ISO language like "pt") and read each one's replies."""
    params = {"q": query, "sort": sort}
    if lang:
        params["lang"] = lang
    log(f"bluesky: searching '{query}' (sort {sort}, up to {limit} posts)")
    n = 0
    for post in search_windows(params, limit, sort):
        try:
            write_post(w, post, comments)
            n += 1
        except Exception as exc:
            log(f"  skipped {post.get('uri')}: {exc}")
    log(f"bluesky: {n} posts for '{query}'")


def collect_user(w: Writer, handle: str, limit: int = 20, comments: int = 100) -> None:
    """Latest posts of one account (replies by the account excluded), with the replies they received."""
    handle = handle.lstrip("@")
    log(f"bluesky: feed of {handle} (up to {limit} posts)")
    params = {"actor": handle, "filter": "posts_no_replies"}
    for item in _paged("app.bsky.feed.getAuthorFeed", params, "feed", limit):
        post = item.get("post") or {}
        try:
            if post:
                write_post(w, post, comments)
        except Exception as exc:
            log(f"  skipped {post.get('uri')}: {exc}")


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    """Read specific posts: https://bsky.app/profile/<handle>/post/<rkey>."""
    for url in urls:
        m = POST_URL.search(url)
        if not m:
            log(f"  skipped {url}: not a bsky.app post URL")
            continue
        try:
            who = m.group(1)
            if not who.startswith("did:"):
                res = xrpc("com.atproto.identity.resolveHandle", {"handle": who})
                if not res:
                    raise RuntimeError("handle not found")
                who = res["did"]
            uri = f"at://{who}/app.bsky.feed.post/{m.group(2)}"
            data = xrpc("app.bsky.feed.getPosts", {"uris": [uri]})
            posts = (data or {}).get("posts") or []
            if not posts:
                raise RuntimeError("post not found")
            write_post(w, posts[0], comments)
        except Exception as exc:
            log(f"  skipped {url}: {exc}")
