"""App store and Trustpilot reviews, logged out: Google Play, Apple App Store, Trustpilot.

Measured 07/12/2026 (Brazilian residential IP):
- Google Play: google-play-scraper (pip, no key) searches apps by term and pages reviews with a continuation token,
  newest first or most relevant, 100+ per call, with stars, thumbs-up count, version and the developer's reply.
- Apple App Store: iTunes Search API (entity=software) finds apps; the public RSS JSON
  itunes.apple.com/<cc>/rss/customerreviews/page=<n>/id=<id>/sortby=mostrecent/json gives 50 reviews a page and stops
  at page 10 (500 reviews per app per country). The first entry of page 1 can be the app itself (no rating).
- Trustpilot: plain HTTP (curl_cffi included) answers 403; the browser reads the __NEXT_DATA__ JSON of
  /review/<domain>?page=<n>&sort=recency, 20 reviews a page, with a Cloudflare wait of several seconds on first load.
- Records: type review, score = stars (1-5); thumbs-up counts live in extra.helpful. A developer or company reply
  becomes a comment whose parent is the review.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from datetime import datetime

from .common import Record, Writer, browser, fold, iso, log
from .forums import http_json

PLAY_ID = re.compile(r"^[a-zA-Z][\w]*(\.[\w]+)+$")
COUNTRY_OF_LANG = {"pt": "br", "en": "us", "es": "es", "fr": "fr", "de": "de", "it": "it", "ja": "jp", "ko": "kr"}


def named_like(apps: list[dict], query: str) -> list[dict]:
    """The apps whose name shares a word with the query. A package id, a store id or a URL names one app: its hit.
    A made-up name gets nothing (the App Store answers any term with some app)."""
    if PLAY_ID.match(query) or re.fullmatch(r"\d{6,}", query) or "://" in query:
        return apps[:1]
    words = set(re.findall(r"\w{3,}", fold(query)))
    return [a for a in apps if words & set(re.findall(r"\w{3,}", fold(a.get("title") or "")))]


def _dt(v) -> str | None:
    # google-play-scraper builds dates with datetime.fromtimestamp: local wall-clock time without a zone
    return v.astimezone().isoformat() if isinstance(v, datetime) else iso(v)


# ---------- Google Play ----------


def play_apps(query: str, lang: str, country: str, n: int) -> list[dict]:
    """App ids for a search term; a package name or a Play URL is taken as is."""
    from google_play_scraper import app as play_app
    from google_play_scraper import search

    m = re.search(r"play\.google\.com/store/apps/details\?id=([\w.]+)", query)
    pkg = m.group(1) if m else (query if PLAY_ID.match(query) else None)
    if pkg:
        info = play_app(pkg, lang=lang, country=country)
        return [{"appId": pkg, "title": info.get("title")}]
    return [{"appId": r["appId"], "title": r["title"]} for r in search(query, lang=lang, country=country, n_hits=n)]


def play_review_records(app: dict, r: dict) -> list[Record]:
    url = f"https://play.google.com/store/apps/details?id={app['appId']}&reviewId={r['reviewId']}"
    rid = r["reviewId"]
    out = [
        Record(
            "googleplay",
            "review",
            url,
            text=r.get("content") or "",
            id=rid,
            thread_url=url.split("&")[0],
            thread_title=app.get("title"),
            author=r.get("userName"),
            created=_dt(r.get("at")),
            score=r.get("score"),
            community=app["appId"],
            via="google-play-scraper",
            extra={"helpful": r.get("thumbsUpCount"), "version": r.get("appVersion"), "stars": r.get("score")},
        )
    ]
    if r.get("replyContent"):
        out.append(
            Record(
                "googleplay",
                "comment",
                url + "#reply",
                text=r["replyContent"],
                id=rid + ":reply",
                parent_id=rid,
                thread_url=url.split("&")[0],
                thread_title=app.get("title"),
                created=_dt(r.get("repliedAt")),
                community=app["appId"],
                via="google-play-scraper",
                extra={"kind": "developer-reply"},
            )
        )
    return out


def collect_play(w: Writer, app: dict, limit: int, lang: str, country: str, sort: str = "newest") -> int:
    from google_play_scraper import Sort, reviews

    order = Sort.NEWEST if sort == "newest" else Sort.MOST_RELEVANT
    token, got = None, 0
    while got < limit:
        batch, token = reviews(
            app["appId"], lang=lang, country=country, sort=order, count=min(200, limit - got), continuation_token=token
        )
        for r in batch:
            for rec in play_review_records(app, r):
                w.write(rec)
            got += 1
            if got >= limit:
                break
        if not batch or token is None or not token.token:
            break
        time.sleep(1)
    return got


# ---------- Apple App Store ----------


def appstore_apps(query: str, country: str, n: int) -> list[dict]:
    m = re.search(r"/id(\d+)", query) or re.fullmatch(r"(\d{6,})", query)
    if m:
        d = http_json(f"https://itunes.apple.com/lookup?id={m.group(1)}&country={country}")
    else:
        d = http_json(
            f"https://itunes.apple.com/search?term={urllib.parse.quote(query)}&entity=software&country={country}&limit={n}"
        )
    return [{"appId": str(x["trackId"]), "title": x.get("trackName")} for x in (d or {}).get("results", [])]


def _label(node, key):
    v = node.get(key) if isinstance(node, dict) else None
    return v.get("label") if isinstance(v, dict) else None


def appstore_record(app: dict, e: dict, country: str) -> Record | None:
    if "im:rating" not in e:  # page 1 starts with the app's own entry
        return None
    rid = _label(e, "id")
    title, body = _label(e, "title") or "", (e.get("content") or {}).get("label") or ""
    url = f"https://apps.apple.com/{country}/app/id{app['appId']}?see-all=reviews"
    return Record(
        "appstore",
        "review",
        url + f"#{rid}",
        text=(title + "\n\n" + body).strip(),
        id=rid,
        thread_url=url,
        thread_title=app.get("title"),
        author=_label(e.get("author") or {}, "name"),
        created=_label(e, "updated"),
        score=int(_label(e, "im:rating") or 0) or None,
        community=app.get("title") or app["appId"],
        via="public-rss",
        extra={
            "helpful": int(_label(e, "im:voteSum") or 0),
            "votes": int(_label(e, "im:voteCount") or 0),
            "version": _label(e, "im:version"),
            "stars": int(_label(e, "im:rating") or 0),
            "country": country,
        },
    )


def collect_appstore(w: Writer, app: dict, limit: int, country: str) -> int:
    got = 0
    for page in range(1, 11):  # Apple serves 10 pages at most
        d = http_json(
            f"https://itunes.apple.com/{country}/rss/customerreviews/page={page}/id={app['appId']}/sortby=mostrecent/json"
        )
        entries = ((d or {}).get("feed") or {}).get("entry") or []
        if isinstance(entries, dict):
            entries = [entries]
        for e in entries:
            rec = appstore_record(app, e, country)
            if rec:
                w.write(rec)
                got += 1
                if got >= limit:
                    return got
        if not entries:
            break
        time.sleep(0.8)
    return got


def collect(
    w: Writer,
    query: str,
    limit: int = 10,
    comments: int = 100,
    country: str | None = None,
    lang: str | None = None,
    apps: int = 3,
    stores: tuple[str, ...] = ("googleplay", "appstore"),
    sort: str = "newest",
    **_,
) -> None:
    """`limit` reviews per app, for up to `apps` matches of `query` (an app name, a Play package or a store URL).
    The store's country follows the language (pt: br, en: us...) unless given. Store search also returns other
    apps (a search for Nubank gave Mercado Pago and Itaú on 07/12/2026): only apps whose name shares a word with
    the query are read, or the first hit when none does."""
    lang = (lang or "en").lower()
    country = (country or COUNTRY_OF_LANG.get(lang, "us")).lower()
    if "googleplay" in stores:
        try:
            for app in named_like(play_apps(query, lang, country, apps), query):
                n = collect_play(w, app, limit, lang, country, sort)
                log(f"  googleplay {app['appId']} ({app['title']}): {n} reviews")
        except Exception as exc:
            log(f"  skipped googleplay {query!r}: {exc}")
    if "appstore" in stores:
        try:
            for app in named_like(appstore_apps(query, country, apps), query):
                n = collect_appstore(w, app, limit, country)
                log(f"  appstore {app['appId']} ({app['title']}): {n} reviews")
        except Exception as exc:
            log(f"  skipped appstore {query!r}: {exc}")


def collect_urls(
    w: Writer, urls: list[str], comments: int = 100, limit: int = 100, country: str | None = None, lang: str | None = None
) -> None:
    lang = (lang or "en").lower()
    country = (country or COUNTRY_OF_LANG.get(lang, "us")).lower()
    for url in urls:
        try:
            if "trustpilot.com" in url:
                collect_trustpilot(w, url, limit)
            elif "play.google.com" in url:
                for app in play_apps(url, lang, country, 1):
                    log(f"  {url}: {collect_play(w, app, limit, lang, country)} reviews")
            elif "apps.apple.com" in url:
                for app in appstore_apps(url, (re.search(r"apple\.com/(\w\w)/", url) or [0, country])[1], 1):
                    log(f"  {url}: {collect_appstore(w, app, limit, country)} reviews")
            else:
                log(f"  skipped {url}: not a store or Trustpilot URL")
        except Exception as exc:
            log(f"  skipped {url}: {exc}")


# ---------- Trustpilot ----------


def trustpilot_domain(s: str) -> str:
    m = re.search(r"trustpilot\.com/review/([^/?#]+)", s)
    return m.group(1) if m else re.sub(r"^https?://", "", s).split("/")[0]


def next_data(html: str) -> dict | None:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(m.group(1)) if m else None


def trustpilot_records(domain: str, props: dict) -> list[Record]:
    out = []
    unit = props.get("businessUnit") or {}
    name = unit.get("displayName") or domain
    for r in props.get("reviews") or []:
        url = f"https://www.trustpilot.com/reviews/{r['id']}"
        dates = r.get("dates") or {}
        cons = r.get("consumer") or {}
        text = ((r.get("title") or "") + "\n\n" + (r.get("text") or "")).strip()
        out.append(
            Record(
                "trustpilot",
                "review",
                url,
                text=text,
                id=r["id"],
                thread_url=f"https://www.trustpilot.com/review/{domain}",
                thread_title=name,
                author=cons.get("displayName"),
                created=dates.get("publishedDate"),
                score=r.get("rating"),
                lang=r.get("language"),
                community=domain,
                via="browser",
                extra={
                    "helpful": r.get("likes"),
                    "stars": r.get("rating"),
                    "experienced": dates.get("experiencedDate"),
                    "country": cons.get("countryCode"),
                    "verified": (r.get("labels") or {}).get("verification", {}).get("isVerified"),
                },
            )
        )
        reply = r.get("reply")
        if reply and reply.get("message"):
            out.append(
                Record(
                    "trustpilot",
                    "comment",
                    url + "#reply",
                    text=reply["message"],
                    id=r["id"] + ":reply",
                    parent_id=r["id"],
                    thread_url=f"https://www.trustpilot.com/review/{domain}",
                    thread_title=name,
                    created=reply.get("publishedDate"),
                    community=domain,
                    via="browser",
                    extra={"kind": "company-reply"},
                )
            )
    return out


def collect_trustpilot(w: Writer, domain: str, limit: int = 100, comments: int = 100, **_) -> None:
    """Latest reviews of a company, by domain (example.com) or review page URL. 20 reviews a page."""
    domain = trustpilot_domain(domain)
    got = 0
    with browser("en-US") as page:
        for n in range(1, 51):
            page.goto(f"https://www.trustpilot.com/review/{domain}?page={n}&sort=recency", wait_until="domcontentloaded")
            data = None
            for _ in range(12):  # Cloudflare's wait page reloads itself into the real one
                page.wait_for_timeout(2500)
                try:
                    data = next_data(page.content())
                except Exception:
                    data = None
                if data:
                    break
            props = ((data or {}).get("props") or {}).get("pageProps") or {}
            recs = trustpilot_records(domain, props)
            if not recs:
                log(f"  trustpilot {domain}: page {n} empty ({props.get('statusCode') or page.title()[:40]})")
                break
            for rec in recs:
                if rec.type == "review" and got >= limit:
                    break
                w.write(rec)
                got += rec.type == "review"
            if got >= limit:
                break
            time.sleep(1.5)
    log(f"  trustpilot {domain}: {got} reviews")
