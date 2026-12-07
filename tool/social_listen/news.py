"""News articles without API keys: Google News and Bing News RSS search, redirects resolved, full text extracted.

Measured 07/12/2026:
- Google News RSS search (hl/gl/ceid pick language and country) answers 200 with up to ~100 items: title, source
  name and site, publication date. Item links are news.google.com/rss/articles/<id> redirects, not the article.
- Resolving the redirect: ids starting "AU_yqL" (new format) carry no URL, so the page is fetched for its signature and
  timestamp and a batchexecute call returns the real URL; the old "http..." ids are plain protobuf and decode offline.
  Needs plain HTTP only (curl_cffi), no browser, ~1 s per link.
- Bing News RSS (format=rss) answers 200 with ~10-20 items per query; the link carries the real URL in &url=.
  Its `mkt` parameter picks language and country.
- Many publishers refuse plain HTTP (403, paywall): the browser fallback in web.fetch_html reads those; a paywalled
  page yields only its visible lead, and the record says so in extra.words.
"""

from __future__ import annotations

import base64
import contextlib
import json
import re
import time
import urllib.parse
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlparse

from . import web
from .common import Record, Writer, iso, log

GOOGLE = {
    "en": ("en-US", "US", "US:en"),
    "pt": ("pt-BR", "BR", "BR:pt-419"),
    "es": ("es-419", "MX", "MX:es-419"),
    "fr": ("fr", "FR", "FR:fr"),
    "de": ("de", "DE", "DE:de"),
}
BING_MKT = {"en": "en-US", "pt": "pt-BR", "es": "es-ES", "fr": "fr-FR", "de": "de-DE"}
BATCH_URL = "https://news.google.com/_/DotsSplashUi/data/batchexecute"


def google_id(link: str) -> str:
    return urlparse(link).path.rsplit("/", 1)[-1]


def decode_old(gid: str) -> str | None:
    """Old-format ids embed the URL in a protobuf: base64 -> bytes that contain it after a length byte."""
    try:
        raw = base64.urlsafe_b64decode(gid + "=" * (-len(gid) % 4))
    except ValueError:
        return None
    m = re.search(rb"https?://[\x21-\x7e]+", raw)
    return m.group(0).decode() if m else None


def resolve_google(link: str, session=None) -> str | None:
    """news.google.com/rss/articles/<id> -> the publisher's URL (None when it cannot be resolved)."""
    from curl_cffi import requests

    gid = google_id(link)
    if (url := decode_old(gid)) is not None:
        return url
    s = session or requests.Session(impersonate="chrome")
    r = s.get(f"https://news.google.com/rss/articles/{gid}", timeout=20)
    if r.status_code != 200:
        return None
    import lxml.html

    el = lxml.html.fromstring(r.text).xpath("//c-wiz/div[@jscontroller][@data-n-a-sg]")
    if not el:
        return None
    sg, ts = el[0].get("data-n-a-sg"), el[0].get("data-n-a-ts")
    inner = json.dumps(
        [
            "garturlreq",
            [
                ["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
                "X",
                "X",
                1,
                [1, 1, 1],
                1,
                1,
                None,
                0,
                0,
                None,
                0,
            ],
            gid,
            int(ts),
            sg,
        ],
        separators=(",", ":"),
    )
    body = "f.req=" + urllib.parse.quote(json.dumps([[["Fbv4je", inner, None, "generic"]]], separators=(",", ":")))
    r = s.post(BATCH_URL, data=body, headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}, timeout=20)
    if r.status_code != 200:
        return None
    for line in r.text.split("\n"):
        if line.startswith('[["wrb.fr"'):
            with contextlib.suppress(ValueError, KeyError, IndexError, TypeError):
                payload = json.loads(json.loads(line)[0][2])
                return payload[1]
    return None


def bing_real_url(link: str) -> str:
    q = parse_qs(urlparse(link).query)
    return q["url"][0] if q.get("url") else link


def parse_news(xml: bytes, source: str) -> list[dict]:
    """RSS bytes -> [{title, link, published, source, source_url, summary}]."""
    import feedparser

    out = []
    for e in feedparser.parse(xml).entries:
        src = e.get("source") or {}
        try:
            published = parsedate_to_datetime(e.get("published", "")).isoformat()
        except (TypeError, ValueError):
            published = None
        out.append(
            {
                "title": re.sub(r"\s+-\s+" + re.escape(src.get("title", "\0")) + r"$", "", e.get("title", "")),
                "link": e.get("link", ""),
                "published": published,
                "source": src.get("title") or e.get("news_source") or "",
                "source_url": src.get("href", ""),
                "feed": source,
            }
        )
    return out


def search_google(query: str, lang: str, since: str | None = None) -> list[dict]:
    from curl_cffi import requests

    hl, gl, ceid = GOOGLE.get(lang, GOOGLE["en"])
    q = query + {"day": " when:1d", "week": " when:7d", "month": " when:30d", "year": " when:1y"}.get(since or "", "")
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote_plus(q)}&hl={hl}&gl={gl}&ceid={ceid}"
    r = requests.get(url, impersonate="chrome", timeout=25)
    return parse_news(r.content, "google-news") if r.status_code == 200 else []


def search_bing(query: str, lang: str, since: str | None = None) -> list[dict]:
    from curl_cffi import requests

    mkt = BING_MKT.get(lang, "en-US")
    url = f"https://www.bing.com/news/search?q={urllib.parse.quote_plus(query)}&format=rss&mkt={mkt}&setlang={mkt}"
    r = requests.get(url, impersonate="chrome", timeout=25)
    items = parse_news(r.content, "bing-news") if r.status_code == 200 else []
    for it in items:
        it["link"] = bing_real_url(it["link"])
    return items


def collect(w: Writer, query: str, limit: int = 10, comments: int = 0, lang: str = "en", since: str | None = None) -> None:
    """Search Google News then Bing News for `query` and write each article's full text.
    `comments` is accepted for a uniform signature; news pages are read for the article only. lang: "en" | "pt" | ..."""
    from curl_cffi import requests

    lang = (lang or "en").lower().split("-")[0]
    items: list[dict] = []
    for fn in (search_google, search_bing):
        try:
            got = fn(query, lang, since)
        except Exception as e:
            log(f"  {fn.__name__}: {e.__class__.__name__}")
            continue
        log(f"  {fn.__name__}: {len(got)} items")
        items += got
    session = requests.Session(impersonate="chrome")
    br = web.Browsers(web.MARKET.get(lang, "en-US"))
    seen: set[str] = set()
    done = 0
    try:
        for it in items:
            if done >= limit:
                break
            try:
                url = resolve_google(it["link"], session) if "news.google.com" in it["link"] else it["link"]
                if not url:
                    log(f"  skipped {it['title'][:60]}: could not resolve the Google News link")
                    continue
                key = url.split("?")[0].rstrip("/")
                if key in seen:
                    continue
                seen.add(key)
                html, via = web.fetch_html(url, br)
                art = web.extract(html, url) if html else None
                host = (urlparse(url).hostname or "").removeprefix("www.")
                if art and len(art["text"].split()) >= 40:
                    w.write(
                        Record(
                            "news",
                            "article",
                            url,
                            text=art["text"],
                            id=web.article_id(url),
                            thread_url=url,
                            thread_title=art["title"] or it["title"],
                            author=art["author"],
                            created=iso(art["date"]) or it["published"],
                            lang=art["lang"] or lang,
                            community=it["source"] or art["sitename"] or host,
                            via=f"rss+{via}",
                            extra={"feed": it["feed"], "words": len(art["text"].split()), "source_url": it["source_url"]},
                        )
                    )
                    done += 1
                    log(f"  {host}: {len(art['text'].split())} words ({done}/{limit})")
                else:
                    # keep the headline so the item is not lost; the text is behind a wall or empty
                    w.write(
                        Record(
                            "news",
                            "article",
                            url,
                            text=it["title"],
                            id=web.article_id(url),
                            thread_url=url,
                            thread_title=it["title"],
                            created=it["published"],
                            lang=lang,
                            community=it["source"] or host,
                            via="rss",
                            extra={"feed": it["feed"], "words": 0, "headline_only": True},
                        )
                    )
                    done += 1
                    log(f"  {host}: headline only, page not readable ({done}/{limit})")
            except Exception as e:
                log(f"  skipped {it['title'][:60]}: {e.__class__.__name__}: {str(e)[:100]}")
            time.sleep(0.5)
    finally:
        br.close()


def collect_urls(w: Writer, urls: list[str], comments: int = 0) -> None:
    """Specific article URLs: their full text, as news records."""
    web.collect_urls(w, urls, comments, platform="news")
