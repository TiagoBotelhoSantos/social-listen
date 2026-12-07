"""Meta's three platforms read without a login: shared helpers plus Instagram comments and discovery.

Measured 07/12/2026 (plain HTTP with curl_cffi's Chrome TLS, no account, no browser unless noted):
- Instagram comments: the post page carries the LSD token in its HTML and a csrftoken cookie. With them,
  POST /api/graphql, doc_id 29066632289630283 (PolarisLoggedOutDesktopWWWPostCommentsPaginationQuery,
  variables {after, first, media_id}) answers logged out with top-level comments: text, author, date,
  likes, reply count. It pages with a cursor, about 20 to 24 per call. One post with 311 comments
  returned 188 top-level ones (the rest are replies, which this query does not list); another with
  248 returned 92. Replies and the old doc_id 8845758582119845 do not work logged out ("Rate limit
  exceeded" / 401), and /api/v1/media/<id>/comments/, /api/v1/media/<id>/info/ and
  /web/comments/<id>/ answer 401, an HTML shell or 404. The embed page (/embed/captioned/) carries
  only the comment count ("View all 11 comments"), never the comments.
- Instagram hashtag pages and web_profile_info redirect to login. Discovery goes through web search:
  `site:instagram.com/p <term>` on Yahoo and Bing returns post URLs without login (DuckDuckGo's HTML
  endpoint answers 202 "anomaly" after a few queries from one IP, so it is only the last resort).
  Search engines return roughly 10 results per page and run dry after 3 to 5 pages, so a term yields
  tens of posts, not thousands.
"""

from __future__ import annotations

import base64
import json
import re
import time
import unicodedata
import urllib.parse
from collections.abc import Iterator

from .common import log

CHROME = "chrome"
IG_APP_ID = "936619743392459"
IG_COMMENTS_DOC = "29066632289630283"
IG_COMMENTS_QUERY = "PolarisLoggedOutDesktopWWWPostCommentsPaginationQuery"
SJS_RE = re.compile(r'<script type="application/json"[^>]*data-sjs[^>]*>(.*?)</script>', re.S)
BING_LINK_RE = re.compile(r"[?&;]u=a1([A-Za-z0-9_\-]+)")


def http():
    """A curl_cffi session that looks like Chrome at the TLS level (Meta and the search engines check it)."""
    from curl_cffi import requests

    return requests.Session(impersonate=CHROME)


def get(session, url: str, tries: int = 3, **kw):
    """GET with backoff on 429 and 5xx; returns the last response."""
    r = None
    for i in range(tries):
        r = session.get(url, timeout=30, **kw)
        if r.status_code not in (429, 500, 502, 503):
            break
        time.sleep(2 * (i + 1))
    return r


def walk(x) -> Iterator[dict]:
    """Every dict inside a parsed JSON value, parents before children."""
    if isinstance(x, dict):
        yield x
        for v in x.values():
            yield from walk(v)
    elif isinstance(x, list):
        for v in x:
            yield from walk(v)


def data_sjs(html: str, needle: str = "") -> Iterator[object]:
    """The parsed JSON of each <script data-sjs> block (Meta's server-rendered data), optionally only
    those containing a substring, which is cheaper than parsing all of them."""
    for raw in SJS_RE.findall(html):
        if needle and needle not in raw:
            continue
        try:
            yield json.loads(raw)
        except json.JSONDecodeError:
            continue


def fold(text: str) -> str:
    """Lowercase without accents, so "menopausa" matches "Menopausa" and "menopáusia" matches "menopausia"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def on_topic(text: str, query: str) -> bool:
    """Web search is loose (an exact phrase with no hit returns unrelated posts), so a discovered post is
    kept only when its own text holds at least one word of the query."""
    words = [fold(x) for x in re.findall(r"\w{4,}", query)] or [fold(query)]
    body = fold(text)
    return any(x in body for x in words)


# --- web search discovery -----------------------------------------------------------------------


def _bing_targets(text: str) -> str:
    """Bing hides result URLs in a base64 `u=a1...` parameter; decode them so a plain regex finds them."""
    out = []
    for b in BING_LINK_RE.findall(text):
        try:
            out.append(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode())
        except (ValueError, UnicodeDecodeError):
            continue
    return "\n".join(out)


def _engine_pages(session, engine: str, query: str, page: int) -> str:
    q = urllib.parse.quote(query)
    urls = {
        "yahoo": f"https://search.yahoo.com/search?p={q}&b={page * 7 + 1}",
        "bing": f"https://www.bing.com/search?q={q}&first={page * 10 + 1}&count=10",
        "ddg": f"https://html.duckduckgo.com/html/?q={q}&s={page * 30}",
    }
    r = get(session, urls[engine])
    if r.status_code != 200:  # DuckDuckGo answers 202 once it flags the address
        return ""
    return urllib.parse.unquote(urllib.parse.unquote(r.text)) + "\n" + _bing_targets(r.text)


def web_search(query: str, pattern: str, limit: int, pages: int = 5) -> list[str]:
    """Result URLs matching a regex (group 0 is returned, in order of appearance, without duplicates).
    Tries Yahoo, Bing and DuckDuckGo in turn, a few pages each, until `limit` matches are found."""
    rx = re.compile(pattern)
    found: list[str] = []
    session = http()
    for engine in ("yahoo", "bing", "ddg"):
        for page in range(pages):
            before = len(found)
            for m in rx.finditer(_engine_pages(session, engine, query, page)):
                if m.group(0) not in found:
                    found.append(m.group(0))
            if len(found) >= limit:
                return found[:limit]
            if page and len(found) == before:
                break  # this engine ran dry
            time.sleep(1.2)
    return found[:limit]


# --- Instagram ------------------------------------------------------------------------------------

IG_POST_RE = re.compile(r"instagram\.com/(?:[\w.]+/)?(p|reel|reels|tv)/([A-Za-z0-9_-]{6,})")


def instagram_post_url(text: str) -> str | None:
    m = IG_POST_RE.search(text)
    if not m:
        return None
    kind = "reel" if m.group(1) in ("reel", "reels") else "p"
    return f"https://www.instagram.com/{kind}/{m.group(2)}/"


def instagram_search(term: str, limit: int) -> list[str]:
    """Instagram post and reel URLs about a term, found through web search (hashtag pages need a login)."""
    seen: list[str] = []
    for site in ("instagram.com/p", "instagram.com/reel"):
        hits = web_search(f'site:{site} "{term}"', r"instagram\.com/(?:[\w.]+/)?(?:p|reel|reels|tv)/[A-Za-z0-9_-]{6,}", limit)
        for h in hits:
            u = instagram_post_url(h)
            if u and u not in seen:
                seen.append(u)
        if len(seen) >= limit:
            break
    return seen[:limit]


def shortcode(url: str) -> str | None:
    m = re.search(r"/(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else None


def parse_ig_comments(payload: dict) -> tuple[list[dict], str | None]:
    """(comments, next cursor) from one logged-out GraphQL answer; raises on an error answer."""
    if payload.get("errors"):
        raise RuntimeError(str(payload["errors"][0].get("message")))
    conn = ((payload.get("data") or {}).get("xig_polaris_media") or {}).get("comments_connection") or {}
    out = []
    for edge in conn.get("edges") or []:
        n = edge.get("node") or {}
        if not n.get("text") and not n.get("id"):
            continue
        out.append(
            {
                "id": str(n.get("pk") or n.get("id")),
                "text": n.get("text") or "",
                "created": n.get("created_at"),
                "likes": n.get("comment_like_count"),
                "author": (n.get("user") or {}).get("username"),
                "replies": n.get("child_comment_count"),
                "parent_id": n.get("parent_comment_id"),
            }
        )
    info = conn.get("page_info") or {}
    return out, (info.get("end_cursor") if info.get("has_next_page") else None)


def _ig_form(lsd: str, media_id: str, after: str | None) -> dict:
    return {
        "av": "0",
        "__d": "www",
        "__a": "1",
        "__comet_req": "7",
        "lsd": lsd,
        "fb_api_caller_class": "RelayModern",
        "fb_api_req_friendly_name": IG_COMMENTS_QUERY,
        "variables": json.dumps({"after": after, "first": 24, "media_id": media_id}),
        "server_timestamps": "true",
        "doc_id": IG_COMMENTS_DOC,
    }


def instagram_comments_logged_out(page, url: str, limit: int) -> list[dict]:
    """Top-level comments of a public post, no login. `page` is an optional Playwright page: when plain HTTP
    is refused it is used instead (the same request runs from inside the page). Replies are not listed by
    this query. Each dict has id, text, created (epoch), likes, author, replies, parent_id."""
    code = shortcode(url)
    if not code or limit <= 0:
        return []
    try:
        got = _ig_comments_http(code, limit)
    except Exception as exc:
        if page is None:
            raise
        log(f"  instagram comments over HTTP failed ({exc}); trying inside the browser")
        got = []
    if not got and page is not None:
        got = _ig_comments_page(page, code, limit)
    return got[:limit]


def _ig_comments_http(code: str, limit: int) -> list[dict]:
    session = http()
    r = get(session, f"https://www.instagram.com/p/{code}/")
    lsd = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', r.text)
    mid = re.search(r'"media_id":"(\d+)"', r.text)
    if r.status_code != 200 or not lsd or not mid:
        raise RuntimeError(f"post page unreadable (HTTP {r.status_code})")
    headers = {
        "x-ig-app-id": IG_APP_ID,
        "x-csrftoken": session.cookies.get("csrftoken") or "",
        "x-fb-lsd": lsd.group(1),
        "x-asbd-id": "129477",
        "origin": "https://www.instagram.com",
        "referer": f"https://www.instagram.com/p/{code}/",
    }
    out: dict[str, dict] = {}
    after = None
    for _ in range(max(2, limit // 15 + 2)):  # hard cap: calls return 20 to 24 comments
        r = session.post(
            "https://www.instagram.com/api/graphql", data=_ig_form(lsd.group(1), mid.group(1), after), headers=headers, timeout=30
        )
        if r.status_code in (429, 560):
            time.sleep(5)
            continue
        batch, after = parse_ig_comments(r.json())
        out.update({c["id"]: c for c in batch})
        if not after or len(out) >= limit:
            break
        time.sleep(0.8)
    return list(out.values())


IG_PAGE_JS = """async ([form, lsd, csrf]) => {
  const r = await fetch('/api/graphql', {method: 'POST', credentials: 'include',
    headers: {'x-ig-app-id': 'APP_ID', 'x-csrftoken': csrf, 'x-fb-lsd': lsd, 'x-asbd-id': '129477',
              'content-type': 'application/x-www-form-urlencoded'},
    body: new URLSearchParams(form).toString()});
  return await r.text();
}""".replace("APP_ID", IG_APP_ID)


def _ig_comments_page(page, code: str, limit: int) -> list[dict]:
    page.goto(f"https://www.instagram.com/p/{code}/", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    html = page.content()
    lsd = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', html)
    mid = re.search(r'"media_id":"(\d+)"', html)
    if not lsd or not mid:
        return []
    csrf = page.evaluate("(document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''")
    out: dict[str, dict] = {}
    after = None
    for _ in range(max(2, limit // 15 + 2)):
        raw = page.evaluate(IG_PAGE_JS, [_ig_form(lsd.group(1), mid.group(1), after), lsd.group(1), csrf])
        batch, after = parse_ig_comments(json.loads(raw))
        out.update({c["id"]: c for c in batch})
        if not after or len(out) >= limit:
            break
        page.wait_for_timeout(800)
    return list(out.values())
