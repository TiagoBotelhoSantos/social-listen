"""Telegram public channels: the logged-out web preview (t.me/s/<channel>), no account, no API id.

Measured 07/12/2026 (Brazilian residential IP):
- https://t.me/s/<channel> answers 200 with the last 20 posts as plain HTML (text, ISO date, views, reactions,
  forwarded-from, reply link); `?before=<id>` pages back, 20 per page. `?q=<text>` is a real in-channel search.
  Channels that disabled the preview (and every private group) return 200 with zero posts.
- Comments live in the channel's linked discussion group and are NOT in the preview. The embed
  https://t.me/<channel>/<id>?embed=1&discussion=1&comments_limit=N does render them logged out, but only when
  the channel has comments on and the post has any ("Discussion is not available" otherwise). It returns the
  first page only; "load more" needs a login-bound POST, so comments per post are capped at that first page.
  Authors of comments are blank in the embed (names hidden logged out), so `author` is None there.
- Discovery: no search inside Telegram without an account. https://lyzem.com/search?q= (a public index of
  Telegram posts and channels, no login, plain GET, up to 50 hits per page) works and gives channel names and
  post links. tgstat.com answers 200 to a Chrome-fingerprinted client but its channel list is JS/paywall driven
  (not parsed); telemetr.io 403/404; DuckDuckGo html 202 (bot challenge); Bing and Google return no t.me links.
- Live collect("menopausa", limit=60, comments=50): lyzem named 15 channels (mostly Italian: the word is shared),
  8 of them had a readable preview with matching posts -> 60 posts + 65 comments. collect("menopause", limit=40):
  8 channels found, 4 with matches -> 11 posts + 22 comments. Roughly half of discovered names are groups or
  channels without preview and yield 0. Lyzem ignores its language filter, so use words of the target language.
"""

from __future__ import annotations

import html
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

from .common import Record, Writer, iso, log

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
LYZEM = "https://lyzem.com/search"
POST_URL = re.compile(r"https?://t\.me/(?:s/)?([A-Za-z][A-Za-z0-9_]{3,})/(\d+)")
PAGE_PAUSE = 0.8
MAX_PAGES = 40
MAX_DISCOVERY_PAGES = 3


def fetch(url: str, tries: int = 3) -> str | None:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                log(f"  telegram {url[:70]}: HTTP {exc.code}")
                return None
            time.sleep(min(int(exc.headers.get("Retry-After") or 0) or 5 * (i + 1), 60))
        except (urllib.error.URLError, TimeoutError) as exc:
            log(f"  telegram {url[:70]}: {exc} (try {i + 1}/{tries})")
            time.sleep(2 * (i + 1))
    return None


def to_text(fragment: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", fragment or "")
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def count(text: str | None) -> int | None:
    """'19.5K' -> 19500, '1.2M' -> 1200000, '842' -> 842."""
    m = re.fullmatch(r"\s*([\d.,]+)\s*([KkMm]?)\s*", text or "")
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return int(n * {"": 1, "k": 1_000, "m": 1_000_000}[m.group(2).lower()])


def parse_posts(page: str) -> list[dict]:
    """Posts of a t.me/s page, in page order (oldest first)."""
    out = []
    for block in page.split("tgme_widget_message_wrap")[1:]:
        m = re.search(r'data-post="([^"]+)/(\d+)"', block)
        if not m:
            continue
        text = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        reactions = [
            count(re.sub(r"<[^>]+>", "", r)) for r in re.findall(r'class="tgme_reaction[^"]*">(.*?)</span>', block, re.S)
        ]
        reactions = [r for r in reactions if r is not None]
        out.append(
            {
                "channel": m.group(1),
                "id": int(m.group(2)),
                "text": to_text(text.group(1)) if text else "",
                "date": (re.search(r'<time datetime="([^"]+)"', block) or [None, None])[1],
                "views": count((re.search(r'tgme_widget_message_views">([^<]*)', block) or [None, None])[1]),
                "reactions": sum(reactions) if reactions else None,
                "forwarded_from": to_text(
                    (re.search(r"tgme_widget_message_forwarded_from_name[^>]*>(.*?)</", block, re.S) or [None, ""])[1]
                )
                or None,
                "has_media": bool(re.search(r"tgme_widget_message_(photo|video|document|roundvideo|voice|poll)", block)),
                "reply_to": (re.search(r'tgme_widget_message_reply[^>]*href="[^"]*/(\d+)"', block) or [None, None])[1],
                "title": to_text((re.search(r"tgme_widget_message_owner_name[^>]*>(.*?)</a>", block, re.S) or [None, ""])[1])
                or None,
            }
        )
    return out


def parse_comments(page: str) -> list[dict]:
    """Comments from the discussion embed: id, text, ISO date, id of the comment replied to."""
    out = []
    for block in page.split("js-widget_message_wrap")[1:]:
        m = re.search(r'data-post-id="(\d+)"', block)
        text = re.search(r'class="tgme_widget_message_text js-message_text"[^>]*>(.*?)</div>', block, re.S)
        if not m or not text:
            continue
        reply = re.search(r'tgme_widget_message_reply[^"]*"[^>]*data-reply-to="(\d+)"', block) or re.search(
            r'data-reply-to="(\d+)"[^>]*tgme_widget_message_reply', block
        )
        who = re.search(r"tgme_widget_message_author_name[^>]*><span[^>]*>([^<]*)</span>", block)
        out.append(
            {
                "id": int(m.group(1)),
                "text": to_text(text.group(1)),
                "date": (re.search(r'<time datetime="([^"]+)"', block) or [None, None])[1],
                "reply_to": reply.group(1) if reply else None,
                "author": (who.group(1).strip() if who else "") or None,
            }
        )
    return out


def post_url(channel: str, pid: int) -> str:
    return f"https://t.me/{channel}/{pid}"


def shape_post(p: dict) -> Record:
    extra = {"reactions": p["reactions"], "forwarded_from": p["forwarded_from"], "has_media": p["has_media"] or None}
    return Record(
        "telegram",
        "post",
        post_url(p["channel"], p["id"]),
        text=p["text"],
        id=f"{p['channel']}/{p['id']}",
        parent_id=f"{p['channel']}/{p['reply_to']}" if p["reply_to"] else None,
        author=p["channel"],
        created=iso(p["date"]),
        score=p["reactions"],
        views=p["views"],
        community=p["title"] or p["channel"],
        via="web-preview",
        extra={k: v for k, v in extra.items() if v is not None},
    )


def shape_comment(c: dict, p: dict) -> Record:
    return Record(
        "telegram",
        "comment",
        f"{post_url(p['channel'], p['id'])}?comment={c['id']}",
        text=c["text"],
        id=f"{p['channel']}/{p['id']}?comment={c['id']}",
        parent_id=f"{p['channel']}/{p['id']}?comment={c['reply_to']}" if c["reply_to"] else f"{p['channel']}/{p['id']}",
        thread_url=post_url(p["channel"], p["id"]),
        author=c["author"],
        created=iso(c["date"]),
        community=p["title"] or p["channel"],
        via="web-preview",
    )


def read_comments(p: dict, cap: int) -> list[dict]:
    if cap <= 0:
        return []
    page = fetch(f"{post_url(p['channel'], p['id'])}?embed=1&discussion=1&comments_limit={min(cap, 200)}", tries=2)
    return parse_comments(page)[:cap] if page else []


def channel_posts(channel: str, query: str | None = None, max_pages: int = MAX_PAGES):
    """Yield a channel's posts newest first, paging back with ?before=. With `query`, Telegram's own in-channel
    search is used, so only matching posts come back."""
    before = None
    for _ in range(max_pages):
        q = {}
        if query:
            q["q"] = query
        if before:
            q["before"] = before
        page = fetch(f"https://t.me/s/{channel}" + (f"?{urllib.parse.urlencode(q)}" if q else ""))
        posts = parse_posts(page) if page else []
        if not posts:
            return
        yield from sorted(posts, key=lambda x: -x["id"])
        oldest = min(p["id"] for p in posts)
        if oldest <= 1 or oldest == before:
            return
        before = oldest
        time.sleep(PAGE_PAUSE)


def discover(query: str, max_channels: int = 15) -> list[str]:
    """Channels talking about `query`, ranked by how many Lyzem hits point at them (channel hits count 3x)."""
    score: Counter = Counter()
    for page_no in range(1, MAX_DISCOVERY_PAGES + 1):
        page = fetch(f"{LYZEM}?{urllib.parse.urlencode({'q': query, 'f': 'all', 'l': '', 'p': page_no, 'per-page': 50})}")
        if not page:
            break
        hits = re.findall(r'title="(\w+)"[\s\S]*?class="search-result-title">\s*<a href="https://t\.me/([^"]+)"', page)
        if not hits:
            break
        for kind, path in hits:
            m = re.match(r"([A-Za-z][A-Za-z0-9_]{3,})(?:/\d+)?$", path)
            if m and m.group(1).lower() not in ("s", "joinchat", "addstickers"):
                score[m.group(1)] += 1 if kind == "post" else 3
        time.sleep(PAGE_PAUSE)
    found = [c for c, _ in score.most_common(max_channels)]
    if len(found) < max_channels:
        # Lyzem indexes mostly Russian, Portuguese and Persian channels: for other languages (English came back
        # empty for "perimenopause" on 07/12/2026) web search for t.me pages finds channels; each channel is then
        # searched for the query itself, so an off-topic one costs one page and yields nothing.
        found += [c for c in web_channels(query, 2 * max_channels) if c not in found][: max_channels - len(found)]
    return found


def channel_of(url: str) -> str | None:
    m = re.match(r"https?://t\.me/(?:s/)?([A-Za-z][A-Za-z0-9_]{3,})(?:[/?#]|$)", url)
    if not m or m.group(1).lower() in ("s", "joinchat", "addstickers", "share", "proxy", "iv"):
        return None
    return m.group(1)


def web_channels(query: str, limit: int) -> list[str]:
    from . import web

    try:
        hits = web.search(f"site:t.me {query}", limit=limit)
    except Exception as exc:
        log(f"  telegram: web search failed: {exc}")
        return []
    return list(dict.fromkeys(c for h in hits if (c := channel_of(h.url))))


def write_post(w: Writer, p: dict, comments: int) -> None:
    w.write(shape_post(p))
    got = read_comments(p, comments)
    for c in got:
        w.write(shape_comment(c, p))
    log(f"  {post_url(p['channel'], p['id'])}  views {p['views']}  comments read {len(got)}")


def collect_channel(
    w: Writer, channel: str, limit: int = 20, comments: int = 100, query: str | None = None, since_id: int = 0
) -> int:
    """Newest `limit` posts of one public channel (only those matching `query` if given), with comments when the
    channel has them. Returns the number of posts written."""
    channel = channel.lstrip("@").removeprefix("https://t.me/").removeprefix("s/").strip("/")
    n = 0
    for p in channel_posts(channel, query):
        if n >= limit or p["id"] <= since_id:
            break
        try:
            write_post(w, p, comments)
            n += 1
        except Exception as exc:
            log(f"  skipped {post_url(channel, p['id'])}: {exc}")
    log(f"telegram: {channel}: {n} posts")
    return n


def collect(
    w: Writer,
    query: str,
    limit: int = 10,
    comments: int = 100,
    channels: list[str] | None = None,
    max_channels: int = 15,
    per_channel: int = 20,
) -> None:
    """Find public channels about `query` (Lyzem index), then read each channel's posts that match the query
    through Telegram's in-channel search, up to `limit` posts in total. Pass `channels` to skip discovery."""
    found = channels or discover(query, max_channels)
    log(f"telegram: {len(found)} channels for '{query}': {', '.join(found[:8])}{' ...' if len(found) > 8 else ''}")
    total = 0
    for ch in found:
        if total >= limit:
            break
        total += collect_channel(w, ch, min(per_channel, limit - total), comments, query=query)


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    """Read specific posts: https://t.me/<channel>/<id> (or the t.me/s/ form)."""
    for url in urls:
        m = POST_URL.match(url)
        if not m:
            log(f"  skipped {url}: not a t.me post URL")
            continue
        ch, pid = m.group(1), int(m.group(2))
        try:
            page = fetch(f"https://t.me/s/{ch}?before={pid + 1}")
            hit = next((p for p in parse_posts(page or "") if p["id"] == pid), None)
            if not hit:
                raise RuntimeError("post not in the public preview")
            write_post(w, hit, comments)
        except Exception as exc:
            log(f"  skipped {url}: {exc}")
