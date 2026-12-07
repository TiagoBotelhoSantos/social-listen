"""Threads (threads.com) without login: public profiles and post pages with their replies.

Measured 07/12/2026 (plain HTTP with curl_cffi's Chrome TLS, no account, no browser needed):
- A profile page carries, server-rendered in <script data-sjs> JSON, its latest 6 to 7 threads with
  text, date, likes, reply and repost counts. Scrolling in a browser loads no more.
- A post page carries the post and every reply Threads chooses to show (8 of 8 on a post with 8
  replies), plus "related threads" from other people, which this module leaves out. Replies beyond
  what the page ships need a login; scrolling in a browser loads none.
- Search does not exist logged out: /search?q= renders the shell and a "Log in or sign up" wall, and
  the only GraphQL calls the page makes are experiment flags. Discovery therefore uses web search
  (`site:threads.com <term>` on Yahoo and Bing). The engines rank loosely: 31 candidates for "menopause"
  gave 5 posts that really mention it (one with 84 replies and one with 196, 32 read each). Posts
  are filtered by their own text; profiles of known accounts are the reliable path (collect_user).
"""

from __future__ import annotations

import re
import time

from .common import Record, Writer, iso, log
from .meta_public import data_sjs, get, http, on_topic, walk, web_search

POST_URL_RE = r"threads\.(?:com|net)/@[\w.]+/post/[\w-]+"
CODE_RE = re.compile(r"threads\.(?:com|net)/@([\w.]+)/post/([\w-]+)")


def post_url(user: str, code: str) -> str:
    return f"https://www.threads.com/@{user}/post/{code}"


def parse_posts(html: str) -> list[dict]:
    """Every thread post in a Threads page, shaped: id, code, url, author, text, created (epoch), likes,
    replies (count), reposts, lang, is_reply, reply_to (post id). Order follows the page."""
    seen: dict[str, dict] = {}
    for blob in data_sjs(html, "taken_at"):
        for x in walk(blob):
            if not (
                "code" in x and "pk" in x and isinstance(x.get("user"), dict) and "taken_at" in x and "text_post_app_info" in x
            ):
                continue
            pk = str(x["pk"])
            if pk in seen:
                continue
            info = x.get("text_post_app_info") or {}
            user = x["user"].get("username") or ""
            seen[pk] = {
                "id": pk,
                "code": x["code"],
                "url": post_url(user, x["code"]),
                "author": user,
                "text": (x.get("caption") or {}).get("text") or "",
                "created": x.get("taken_at"),
                "likes": x.get("like_count"),
                "replies": info.get("direct_reply_count"),
                "reposts": info.get("repost_count"),
                "lang": x.get("detected_language"),
                "is_reply": bool(info.get("is_reply")),
                "reply_to": str(info["reply_to_post_id"]) if info.get("reply_to_post_id") else None,
            }
    return list(seen.values())


def split_thread(posts: list[dict], code: str) -> tuple[dict | None, list[dict]]:
    """(the post at `code`, its replies). Related threads from other people are not replies and are dropped."""
    main = next((p for p in posts if p["code"] == code), None)
    if main is None:
        return None, []
    replies = [p for p in posts if p is not main and p["is_reply"] and p["reply_to"]]
    return main, replies


def fetch(session, url: str) -> list[dict]:
    r = get(session, url)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    return parse_posts(r.text)


def _record(p: dict, kind: str, community: str | None, main: dict | None = None) -> Record:
    title = (main or p)["text"][:120]
    return Record(
        "threads",
        kind,
        p["url"],
        text=p["text"],
        id=p["id"],
        parent_id=p["reply_to"] if kind == "comment" else None,
        thread_url=(main or p)["url"],
        thread_title=title,
        author=p["author"],
        created=iso(p["created"]),
        score=p["likes"],
        replies=p["replies"],
        lang=p["lang"],
        community=community,
        via="public-html",
        extra={"reposts": p["reposts"]},
    )


def write_thread(w: Writer, session, url: str, comments: int, community: str | None = None, query: str | None = None) -> int:
    """Write one post and up to `comments` of its replies; returns replies written, or -1 when the post is
    off topic for `query` and was left out."""
    m = CODE_RE.search(url)
    if not m:
        raise ValueError("not a Threads post URL")
    posts = fetch(session, post_url(m.group(1), m.group(2)))
    main, replies = split_thread(posts, m.group(2))
    if main is None:
        raise RuntimeError("post not on the page (removed or private)")
    if query and not on_topic(main["text"], query):
        return -1
    w.write(_record(main, "post", community))
    n = 0
    if comments:
        for r in replies[:comments]:
            w.write(_record(r, "comment", community, main))
            n += 1
    log(f"  thread · {main['replies']} replies on Threads, {n} read · {main['text'][:50]!r}")
    return n


def collect_urls(w: Writer, urls: list[str], comments: int = 100, query: str | None = None, limit: int | None = None) -> None:
    """Read each thread URL. With `query`, off-topic posts are left out; with `limit`, stop after that many posts."""
    session = http()
    kept = 0
    for url in urls:
        if limit is not None and kept >= limit:
            break
        try:
            if write_thread(w, session, url, comments, query=query) >= 0:
                kept += 1
            else:
                log(f"  off topic, left out: {url}")
        except Exception as exc:
            log(f"  skipped {url}: {exc}")
        time.sleep(1.0)


def collect_user(w: Writer, handle: str, limit: int = 10, comments: int = 100) -> None:
    """A profile's latest threads (the page ships 6 to 7) and their replies."""
    handle = handle.lstrip("@")
    session = http()
    posts = [
        p
        for p in fetch(session, f"https://www.threads.com/@{handle}")
        if p["author"].lower() == handle.lower() and not p["is_reply"]
    ]
    posts = posts[:limit]
    log(f"threads: {len(posts)} threads on @{handle}")
    for p in posts:
        try:
            if comments:
                write_thread(w, session, p["url"], comments, "@" + handle)
            else:
                w.write(_record(p, "post", "@" + handle))
        except Exception as exc:
            log(f"  skipped {p['url']}: {exc}")
        time.sleep(1.0)


def collect(w: Writer, query: str, limit: int = 10, comments: int = 100, **options) -> None:
    """Discovery by web search (Threads search needs a login), then each thread with its replies. A query
    starting with @ reads that profile instead."""
    if query.startswith("@"):
        collect_user(w, query, limit, comments)
        return
    urls: list[str] = []
    for site in ("threads.com", "threads.net"):
        for variant in (
            f"site:{site} {query}",
            f"site:{site} {query} post",
        ):  # unquoted: a quoted phrase with no hit returns noise
            for u in web_search(variant, POST_URL_RE, limit * 3):
                m = CODE_RE.search(u)
                canonical = post_url(m.group(1), m.group(2)) if m else u
                if canonical not in urls:
                    urls.append(canonical)
            if len(urls) >= limit * 3:
                break
    log(f"threads: {len(urls)} candidates found through web search")
    collect_urls(w, urls, comments, query=query, limit=limit)
