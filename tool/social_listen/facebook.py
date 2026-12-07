"""Facebook without login: public Pages and public posts, with a handful of top comments each.

Measured 07/12/2026 (plain HTTP with curl_cffi's Chrome TLS, a large Page and its posts, no account):
- A Page URL (facebook.com/<page>) returns, server-rendered, about 11 of its latest posts, each with
  text, date, reaction, comment and share counts and up to 10 top-level comments (text, name, date,
  likes). 11 posts and 94 comments came from one request to a 51M-follower Page. There is no
  paging: the next posts only load after a login wall. A post URL (/posts/pfbid..., /permalink/,
  /videos/) returns that post, about 10 comments of its 527 and the Page's recent posts.
- A comment's replies and the comments beyond the first 10 are behind the login wall ("View more
  comments"), so a comment count of 527 yields about 10 read. mbasic.facebook.com redirects to login.
- A public hashtag page shows one post; /search/posts answers "Not Found"; a group, even one that
  says "Anyone can find this group", is private to non-members: only the About box is readable.
  Discovery therefore runs through web search: "facebook.com posts <term>" returns a few post links
  and mostly Pages and groups, so collect() reads each Page found and keeps the posts that mention the
  term (6 posts and 15 comments for "menopause" from 6 Pages; none kept for "menopausa").
"""

from __future__ import annotations

import re
import time

from .common import Record, Writer, iso, log
from .meta_public import data_sjs, get, http, on_topic, walk, web_search

FB_PAGE_RE = (
    r"facebook\.com/(?!groups|hashtag|watch|share|photo|permalink|people|login|search|public)[\w.\-]{4,}(?=[/?\s\"'<&]|$)"
)
FB_POST_RE = (
    r"facebook\.com/(?:[\w.\-]+/(?:posts|videos|photos)/[\w.\-%]+"
    r"|permalink\.php\?[^\s\"'<>&]*story_fbid=\w+[^\s\"'<>]*"
    r"|groups/[\w.\-]+/posts/\d+|reel/\d+)"
)


def normalize(url: str) -> str:
    """https://www.facebook.com/... without tracking parameters (permalink.php keeps its story id)."""
    url = url.strip().split("#")[0]
    if "permalink.php" not in url:
        url = url.split("?")[0]
    url = re.sub(r"^https?://(m|mbasic|web|www)\.facebook\.com", "https://www.facebook.com", url)
    return url if url.startswith("http") else "https://" + url


def _first(node, key: str):
    """First value of `key` anywhere under node (depth-first), or None."""
    for d in walk(node):
        if key in d:
            return d[key]
    return None


def _count(node, key: str) -> int | None:
    """A Facebook count: either a bare number or {"count": n}, taken from the first place it appears."""
    for d in walk(node):
        v = d.get(key)
        if isinstance(v, dict) and isinstance(v.get("count"), int):
            return v["count"]
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    return None


def parse_page(html: str) -> list[dict]:
    """Posts found in a Page or post HTML, newest first as Facebook lists them: each is a dict with
    id, url, text, author, created (epoch), reactions, comments_total, shares and comments (list)."""
    posts: dict[str, dict] = {}

    def visit(x, story_id=None):
        if isinstance(x, dict):
            if x.get("__typename") == "Story" and x.get("post_id") and x.get("creation_time"):
                story_id = str(x["post_id"])
                if story_id not in posts:
                    posts[story_id] = _shape_story(x)
            elif x.get("__typename") == "Comment" and story_id and isinstance(x.get("body"), dict) and "legacy_fbid" in x:
                posts[story_id]["comments"].setdefault(str(x["id"]), _shape_comment(x))
            for v in x.values():
                visit(v, story_id)
        elif isinstance(x, list):
            for v in x:
                visit(v, story_id)

    for blob in data_sjs(html, "creation_time"):
        visit(blob)
    out = []
    for p in posts.values():
        p["comments"] = list(p["comments"].values())
        out.append(p)
    return out


def _comments_total(story: dict) -> int | None:
    for d in walk(story):
        c = d.get("comments")
        if isinstance(c, dict) and isinstance(c.get("total_count"), int):
            return c["total_count"]
    return None


def _shape_story(s: dict) -> dict:
    msg = None
    for d in walk(s.get("comet_sections", s)):
        m = d.get("message")
        if isinstance(m, dict) and m.get("text"):
            msg = m["text"]
            break
    summary = _first(s, "comet_ufi_summary_and_actions_renderer") or {}  # the post's own counts, not a comment's
    actors = s.get("actors") or []
    url = s.get("permalink_url") or _first(s.get("comet_sections") or s, "wwwURL") or ""
    return {
        "id": str(s["post_id"]),
        "url": url,
        "text": msg or "",
        "author": (actors[0].get("name") if actors else None),
        "created": s.get("creation_time"),
        "reactions": _count(summary, "reaction_count"),
        "comments_total": _comments_total(s),
        "shares": _count(summary, "share_count"),
        "comments": {},
    }


def _shape_comment(c: dict) -> dict:
    fb = c.get("feedback") or {}
    return {
        "id": str(c.get("legacy_fbid") or c["id"]),
        "text": (c.get("body") or {}).get("text") or "",
        "author": (c.get("author") or {}).get("name"),
        "created": c.get("created_time"),
        "likes": _count(fb, "reaction_count"),
        "replies": _count(fb, "total_count") if fb.get("replies_fields") else None,
        "depth": c.get("depth"),
    }


def read(session, url: str) -> list[dict]:
    r = get(session, url)
    if r.status_code != 200 or "/login" in str(r.url):
        raise RuntimeError(f"HTTP {r.status_code}: this needs a login")
    return parse_page(r.text)


def write_posts(w: Writer, posts: list[dict], comments: int, community: str | None) -> None:
    for p in posts:
        w.write(
            Record(
                "facebook",
                "post",
                p["url"],
                text=p["text"],
                id=p["id"],
                thread_url=p["url"],
                thread_title=p["text"][:120],
                author=p["author"],
                created=iso(p["created"]),
                score=p["reactions"],
                replies=p["comments_total"],
                community=community,
                via="public-html",
                extra={"shares": p["shares"]},
            )
        )
        n = 0
        for c in p["comments"][:comments]:
            n += 1
            w.write(
                Record(
                    "facebook",
                    "comment",
                    f"{p['url']}{'&' if '?' in p['url'] else '?'}comment_id={c['id']}",
                    text=c["text"],
                    id=c["id"],
                    parent_id=p["id"],
                    thread_url=p["url"],
                    thread_title=p["text"][:120],
                    author=c["author"],
                    created=iso(c["created"]),
                    score=c["likes"],
                    replies=c["replies"],
                    community=community,
                    via="public-html",
                )
            )
        log(f"  post · {p['comments_total']} comments on Facebook, {n} read · {p['text'][:50]!r}")


def is_post_url(url: str) -> bool:
    return bool(re.search(r"/(posts|videos|photos|reel)/|permalink\.php|/groups/[^/]+/posts/", url))


def collect_page(w: Writer, page_url: str, limit: int = 10, comments: int = 10) -> None:
    """The latest posts of a public Page (about 11 at most) with their top comments."""
    session = http()
    url = normalize(page_url if "facebook.com" in page_url else f"https://www.facebook.com/{page_url.lstrip('@/')}")
    posts = read(session, url)
    if posts and posts[0]["url"]:
        # The Page's own HTML renders one post; a post's HTML lists the Page's ~11 latest, each with comments.
        listed = read(session, normalize(posts[0]["url"]))
        known = {p["url"] for p in listed} | {p["text"] for p in listed}
        posts = listed + [p for p in posts if p["url"] not in known and p["text"] not in known]
    posts = posts[:limit]
    log(f"facebook: {len(posts)} posts on {url}")
    write_posts(w, posts, comments, "@" + url.rstrip("/").rsplit("/", 1)[-1])


def collect_urls(w: Writer, urls: list[str], comments: int = 10) -> None:
    """Posts by URL (a post link writes that post only; a Page link writes its latest posts)."""
    session = http()
    for raw in urls:
        url = normalize(raw)
        try:
            posts = read(session, url)
            if is_post_url(url):
                key = re.sub(r"[?#].*", "", url).rstrip("/")
                mine = [p for p in posts if p["url"] and re.sub(r"[?#].*", "", p["url"]).rstrip("/") == key]
                posts = mine or posts[:1]
            write_posts(w, posts, comments, None)
        except Exception as exc:
            log(f"  skipped {url}: {exc}")
        time.sleep(1.0)


def collect(w: Writer, query: str, limit: int = 10, comments: int = 10, **options) -> None:
    """Discovery by web search, then reading what it finds: a post link is read as it is; a Page link is
    read for its latest posts, and only those that mention the query are kept (a Page that ranks for a
    topic usually posts about it, but not every post). A query that starts with @ or is a facebook.com
    Page URL reads that Page without a filter."""
    if query.startswith("@") or "facebook.com/" in query:
        collect_page(w, query if "facebook.com" in query else query[1:], limit, comments)
        return
    posts = web_search(f"facebook.com posts {query}", FB_POST_RE, limit)
    pages = [] if len(posts) >= limit else web_search(f"facebook.com {query}", FB_PAGE_RE, limit)
    log(f"facebook: {len(posts)} posts and {len(pages)} pages found through web search")
    collect_urls(w, ["https://www." + u for u in posts], comments)
    session = http()
    kept = len(posts)
    for u in pages:
        if kept >= limit:
            break
        try:
            listed = read(session, normalize("https://www." + u))
            if listed and listed[0]["url"]:
                listed = read(session, normalize(listed[0]["url"]))
            hits = [p for p in listed if on_topic(p["text"], query)][: limit - kept]
            write_posts(w, hits, comments, "@" + u.rstrip("/").rsplit("/", 1)[-1])
            kept += len(hits)
        except Exception as exc:
            log(f"  skipped {u}: {exc}")
        time.sleep(1.0)
