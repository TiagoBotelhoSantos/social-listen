"""Hacker News through Algolia's public API: stories by keyword, with the full comment tree.

Measured 07/12/2026 (Brazilian residential IP):
- hn.algolia.com/api/v1/search (relevance) and search_by_date answer logged out, no key, with a 10k requests/hour
  per-IP limit that a research run never nears; tags=story keeps comments out of the hit list.
- /api/v1/items/<id> returns the whole nested comment tree in one request (no paging), HTML bodies.
- Comments carry no score: HN hides comment points from everybody, so `score` is null on comments.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .common import Record, Writer, iso, log
from .forums import html_text

API = "https://hn.algolia.com/api/v1"
UA = f"social-listen/{__version__} (research tool)"
ITEM = "https://news.ycombinator.com/item?id="


def api(path: str, params: dict | None = None, tries: int = 3):
    """GET an Algolia endpoint; None after the retries (429 and 5xx back off)."""
    url = f"{API}/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                log(f"  hn {path}: HTTP {exc.code}")
                return None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            log(f"  hn {path}: {exc}")
        time.sleep(2 * (i + 1))
    return None


def search(query: str, limit: int, by_date: bool = False, numeric_filters: str | None = None, tags: str = "story") -> list[dict]:
    """Story hits. numeric_filters is Algolia syntax, e.g. 'points>50,created_at_i>1760000000'."""
    out: list[dict] = []
    page = 0
    while len(out) < limit and page < 20:
        params = {"query": query, "tags": tags, "hitsPerPage": min(100, limit), "page": page}
        if numeric_filters:
            params["numericFilters"] = numeric_filters
        d = api("search_by_date" if by_date else "search", params)
        if not d or not d.get("hits"):
            break
        out += d["hits"]
        if page + 1 >= d.get("nbPages", 1):
            break
        page += 1
    return out[:limit]


def flatten(node: dict, out: list[dict]) -> list[dict]:
    """Depth-first list of every comment under a story item, in reading order."""
    for c in node.get("children") or []:
        if c.get("type") == "comment":
            out.append(c)
        flatten(c, out)
    return out


def story_record(item: dict, comments: int) -> Record:
    sid = item["id"]
    body = html_text(item.get("text") or "", drop_quotes=False)
    link = item.get("url")
    text = "\n\n".join(x for x in (item.get("title") or "", body, link or "") if x)
    return Record(
        "hackernews",
        "post",
        ITEM + str(sid),
        text=text,
        id=str(sid),
        thread_url=ITEM + str(sid),
        thread_title=item.get("title"),
        author=item.get("author"),
        created=iso(item.get("created_at_i")),
        score=item.get("points"),
        replies=comments,
        community="hackernews",
        via="public-api",
        extra={"link": link},
    )


def comment_record(c: dict, story: dict) -> Record | None:
    text = html_text(c.get("text") or "", drop_quotes=False)
    if not text:  # deleted or dead comment
        return None
    sid = story["id"]
    return Record(
        "hackernews",
        "comment",
        f"{ITEM}{c['id']}",
        text=text,
        id=str(c["id"]),
        parent_id=str(c.get("parent_id")),
        thread_url=ITEM + str(sid),
        thread_title=story.get("title"),
        author=c.get("author"),
        created=iso(c.get("created_at_i")),
        score=None,
        community="hackernews",
        via="public-api",
    )


def write_story(w: Writer, sid: int | str, max_comments: int) -> int | None:
    item = api(f"items/{sid}")
    if not item or item.get("type") not in ("story", "poll"):
        return None
    comments = flatten(item, [])
    w.write(story_record(item, len(comments)))
    n = 0
    for c in comments:
        if n >= max_comments:
            break
        rec = comment_record(c, item)
        if rec:
            w.write(rec)
            n += 1
    return n


def story_id(url: str) -> str | None:
    m = re.search(r"[?&]id=(\d+)", url) or re.search(r"/items?/(\d+)", url)
    return m.group(1) if m else None


def collect(
    w: Writer, query: str, limit: int = 10, comments: int = 100, by_date: bool = False, numeric_filters: str | None = None, **_
) -> None:
    hits = search(query, limit, by_date, numeric_filters)
    log(f"  hackernews: {len(hits)} stories for {query!r}")
    for h in hits:
        sid = h.get("objectID")
        try:
            n = write_story(w, sid, comments)
            log(f"  {ITEM}{sid}: {n if n is not None else 'unreadable'} comments")
        except Exception as exc:
            log(f"  skipped {ITEM}{sid}: {exc}")
        time.sleep(0.3)


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    for url in urls:
        sid = story_id(url)
        try:
            n = write_story(w, sid, comments) if sid else None
            log(f"  {url}: {n if n is not None else 'not a story'}")
        except Exception as exc:
            log(f"  skipped {url}: {exc}")
