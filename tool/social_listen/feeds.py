"""RSS, Atom and JSON Feed: blogs, newsletters, podcasts and YouTube channels, read from the feed itself.

Measured 07/12/2026:
- Feed discovery from a site URL: <link rel="alternate" type=rss/atom/json> in the page, then the usual paths
  (/feed, /rss, /atom.xml, /index.xml, /feed.xml, /rss.xml, /feeds/posts/default for Blogger).
- Substack (/feed), WordPress (/feed), Blogger, Medium (medium.com/feed/@user) and YouTube
  (youtube.com/feeds/videos.xml?channel_id=UC...) are plain feeds. A YouTube channel or @handle page
  carries its feed in a <link rel="alternate">, found by discover().
- Feeds often hold only a summary or the first paragraphs: with full_text=True such entries are read through the
  article extractor in web.py (curl_cffi, browser fallback) and written with extra.full_text=true.
- Podcast enclosures (audio/*) are transcribed locally with whisper.cpp when it is installed and the episode is
  shorter than max_minutes; otherwise the show notes are the text.
"""

from __future__ import annotations

import contextlib
import json
import time
from datetime import UTC, datetime
from urllib.parse import urljoin, urlparse

from . import transcribe, web
from .common import Record, Writer, iso, log

COMMON_PATHS = ("/feed", "/rss", "/atom.xml", "/index.xml", "/feed.xml", "/rss.xml", "/feeds/posts/default", "/feed/atom")
FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/feed+json", "application/json")
NO_FULL_TEXT = {"youtube.com", "m.youtube.com", "youtu.be", "vimeo.com"}
SUMMARY_WORDS = 150  # an entry shorter than this is treated as a summary and the page is fetched


def _get(url: str):
    return web.safe_get(url)


def looks_like_feed(body: bytes) -> bool:
    head = body[:2000].lstrip().lower()
    if head.startswith(b"{"):
        return b"jsonfeed.org" in body[:500].lower() or b'"items"' in body[:5000]
    xml_channel = head.startswith(b"<?xml") and b"<channel" in body[:3000]
    return b"<rss" in head or b"<feed" in head or b"<rdf:rdf" in head or xml_channel


def discover(url: str) -> list[str]:
    """Feed URLs for a site: the URL itself if it is a feed, else <link rel=alternate>, else common paths."""
    if not web._public(url):
        raise ValueError("only public http(s) pages")
    try:
        r = _get(url)
    except Exception as e:
        log(f"  discover {url}: {e.__class__.__name__}")
        return []
    if r.status_code == 200 and looks_like_feed(r.content):
        return [url]
    found: list[str] = []
    if r.status_code == 200:
        import lxml.html

        doc = lxml.html.fromstring(r.text)
        for ln in doc.xpath("//link[@rel='alternate'][@href]"):
            if (ln.get("type") or "").lower() in FEED_TYPES:
                found.append(urljoin(str(r.url), ln.get("href")))
    if not found:
        parts = urlparse(str(r.url) if r.status_code == 200 else url)
        origin = f"{parts.scheme}://{parts.netloc}"
        base = origin + parts.path.rstrip("/")
        for cand in dict.fromkeys([base + p for p in COMMON_PATHS] + [origin + p for p in COMMON_PATHS]):
            try:
                c = _get(cand)
            except Exception:
                continue
            if c.status_code == 200 and looks_like_feed(c.content):
                found.append(cand)
                break
    # a site often lists the same feed twice (rss + atom, or per-comment feeds): keep post feeds first
    return sorted(dict.fromkeys(found), key=lambda u: "comments" in u)


def _json_feed(doc: dict) -> list[dict]:
    out = []
    for it in doc.get("items", []):
        a = (it.get("authors") or [{}])[0] or it.get("author") or {}
        out.append(
            {
                "id": it.get("id"),
                "title": it.get("title", ""),
                "link": it.get("url") or it.get("external_url", ""),
                "author": a.get("name"),
                "published": it.get("date_published") or it.get("date_modified"),
                "html": it.get("content_html") or it.get("content_text") or it.get("summary", ""),
                "enclosures": [{"url": x.get("url"), "type": x.get("mime_type", "")} for x in it.get("attachments", [])],
                "duration": None,
                "feed_title": doc.get("title", ""),
            }
        )
    return out


def _entry_date(e) -> str | None:
    t = e.get("published_parsed") or e.get("updated_parsed")
    return datetime(*t[:6], tzinfo=UTC).isoformat() if t else None


def parse_entries(body: bytes, limit: int = 50) -> list[dict]:
    """Feed bytes (RSS, Atom or JSON Feed) -> entries {id,title,link,author,published,html,enclosures,duration,feed_title}."""
    import feedparser

    if body.lstrip().startswith(b"{"):
        return _json_feed(json.loads(body))[:limit]
    f = feedparser.parse(body)
    out = []
    for e in f.entries[:limit]:
        html = ""
        if e.get("content"):
            html = max((c.get("value", "") for c in e.content), key=len)
        if len(html) < len(e.get("summary", "")):
            html = e.get("summary", "")
        out.append(
            {
                "id": e.get("id") or e.get("link"),
                "title": e.get("title", ""),
                "link": e.get("link", ""),
                "author": e.get("author"),
                "published": _entry_date(e),
                "html": html,
                "enclosures": [{"url": x.get("href"), "type": x.get("type", "")} for x in e.get("enclosures", [])],
                "duration": e.get("itunes_duration"),
                "feed_title": f.feed.get("title", ""),
            }
        )
    return out


def parse_feed(url: str, limit: int = 50) -> list[dict]:
    r = _get(url)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    return parse_entries(r.content, limit)


def duration_minutes(d) -> float | None:
    """itunes:duration is seconds, mm:ss or hh:mm:ss."""
    if not d:
        return None
    try:
        parts = [float(x) for x in str(d).split(":")]
    except ValueError:
        return None
    secs = 0.0
    for p in parts:
        secs = secs * 60 + p
    return secs / 60


def write_entry(
    w: Writer, e: dict, feed_url: str, full_text: bool, br, transcribe_audio: bool, max_minutes: float, lang: str | None
) -> bool:
    text = web.html_to_text(e["html"])
    via, extra = "rss", {"feed": feed_url}
    author, created, link = e["author"], e["published"], e["link"] or feed_url
    community = e["feed_title"] or (urlparse(feed_url).hostname or "")
    host = (urlparse(e["link"]).hostname or "").removeprefix("www.")
    # a video page has no article to extract (measured: 23 words of player chrome); its feed description is the text
    if full_text and e["link"] and len(text.split()) < SUMMARY_WORDS and host not in NO_FULL_TEXT and web._public(e["link"]):
        with contextlib.suppress(Exception):
            html, how = web.fetch_html(e["link"], br)
            art = web.extract(html, e["link"]) if html else None
            if art and len(art["text"].split()) > len(text.split()):
                text, via = art["text"], f"rss+{how}"
                extra["full_text"] = True
                author = author or art["author"]
                created = created or iso(art["date"])
                lang = lang or art["lang"]
    audio = next(
        (x["url"] for x in e["enclosures"] if x["type"].startswith("audio") or (x["url"] or "").endswith((".mp3", ".m4a"))), None
    )
    transcript = None
    if audio:
        extra["audio"] = audio
        mins = duration_minutes(e["duration"])
        if transcribe_audio and transcribe.available() and (mins is None or mins <= max_minutes) and web._public(audio):
            log(f"  transcribing {e['title'][:50]} ({mins and round(mins)} min)")
            transcript = transcribe.transcribe_url(audio) or None
            via = "rss+whisper" if transcript else via
        elif mins:
            extra["minutes"] = round(mins)
    if not text.strip() and not transcript:
        return False
    w.write(
        Record(
            "feed",
            "article",
            link,
            text=text,
            id=web.article_id(e["id"] or link),
            thread_url=link,
            thread_title=e["title"],
            author=author,
            created=created,
            transcript=transcript,
            lang=lang,
            community=community,
            via=via,
            extra={**extra, "words": len((transcript or text).split())},
        )
    )
    return True


def collect_feeds(
    w: Writer,
    urls: list[str],
    limit: int = 20,
    full_text: bool = True,
    comments: int = 0,
    transcribe_audio: bool = True,
    max_minutes: float = 90,
    lang: str | None = None,
) -> None:
    """Read up to `limit` entries from each feed or site URL (a site is auto-discovered). `comments` is accepted for a
    uniform signature: feeds carry no comments, but with full_text the page's comments come with web.write_article."""
    br = web.Browsers("en-US")
    try:
        for url in urls:
            try:
                feeds_ = discover(url)
                if not feeds_:
                    log(f"  skipped {url}: no feed found")
                    continue
                entries = parse_feed(feeds_[0], limit)
            except Exception as e:
                log(f"  skipped {url}: {e.__class__.__name__}: {str(e)[:120]}")
                continue
            n = 0
            for e in entries:
                try:
                    n += write_entry(w, e, feeds_[0], full_text, br, transcribe_audio, max_minutes, lang)
                except Exception as err:
                    log(f"  skipped {e.get('link') or e.get('title')}: {err.__class__.__name__}: {str(err)[:100]}")
                time.sleep(0.5)
            log(f"feed {feeds_[0]}: {n}/{len(entries)} entries written")
    finally:
        br.close()


def collect_urls(w: Writer, urls: list[str], comments: int = 0) -> None:
    collect_feeds(w, urls, limit=20, comments=comments)


def collect(w: Writer, query: str, limit: int = 10, comments: int = 0, **options) -> None:
    """For feeds the "query" is a feed or site URL (or several, separated by spaces)."""
    collect_feeds(w, query.split(), limit=limit, comments=comments, **options)
