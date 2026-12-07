"""The open web without API keys: keyword search through public search pages, then the article text of each hit.

Measured 07/12/2026 (see ENGINES for the order used):
- DuckDuckGo HTML (curl_cffi, no browser): ~10 hits per page, site: and kl (region) and df (day/week/month/year) all work;
  the second page (POST) answers HTTP 202 with no hits after a few quick requests, so one page per query is the safe rate.
- Bing (curl_cffi or browser): parses fine (real URLs hidden in bing.com/ck/a?u=a1<base64>, decoded here) but the hits are
  unrelated to the query (sports, celebrities, shops), so it is not in the default chain; engines=["bing"] still selects it.
- Google through Camoufox: no CAPTCHA on a first, low-rate query (7 organic hits); links are /goto?url=.. that answer
  302 to the real page. Expect CAPTCHA at volume, so it is late in the chain.
- Startpage through Camoufox: 10 hits with real URLs; plain HTTP is blocked ("Startpage Blocked").
- Brave Search: HTTP 429 to curl; in the browser it renders, but links are opaque /go/v1#.. tokens, so it is not used.
- Mojeek: an altcha proof-of-work JavaScript challenge even in the browser, so it is not used.
- DuckDuckGo lite: works over HTTP like the HTML page; kept as the last fallback.
Article text: trafilatura over curl_cffi (impersonate chrome); on 401/403/429/503 or a challenge page the same URL is read
through Camoufox. Blog comments: the WordPress REST API when the page is WordPress (real authors and dates), else what
trafilatura finds in the page.
Live runs: "perimenopause brain fog" and "menopausa calorão", 8 pages each from DuckDuckGo: 16 articles (15 over HTTP,
1 through the browser after a TLS certificate error) and 13 comments from blog comment sections; a WordPress post
gave 28 comments with author and date through the REST API. crawl_site on a WordPress blog: sitemap index with 1000
URLs, 5 posts written in ~30 s. trafilatura.sitemap_search hung for over a minute there, so sitemaps are read here.
People first (collect(voices=True), the default), same day: "perimenopause" gave 5 personal stories out of 6 pages
(first person 5.2 to 8.5 words per 100) where the plain search gave Mayo Clinic, Cleveland Clinic and WebMD;
"menopausa calorão" gave 4 pages: one personal account and three doctors' pages kept for their 39 patient comments.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import re
import time
import urllib.parse
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from .common import Record, Writer, browser, iso, log
from .read import _private_host

BLOCK_STATUS = {401, 403, 429, 451, 503}
CHALLENGE = ("just a moment", "verify you are human", "access denied", "enable javascript and cookies", "attention required")
SKIP_EXT = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".mp3", ".zip", ".xml", ".json")
# Search sites and social platforms that have their own collector are not "articles".
NOT_ARTICLES = ("duckduckgo.com", "bing.com", "google.com", "startpage.com")
REGION = {"en": "us-en", "pt": "br-pt", "es": "es-es", "fr": "fr-fr", "de": "de-de", "it": "it-it"}
MARKET = {"en": "en-US", "pt": "pt-BR", "es": "es-ES", "fr": "fr-FR", "de": "de-DE", "it": "it-IT"}
GOOGLE_GL = {"en": "US", "pt": "BR", "es": "ES", "fr": "FR", "de": "DE", "it": "IT"}
DDG_DF = {"day": "d", "week": "w", "month": "m", "year": "y"}
BING_FILTER = {"day": 'ex1:"ez1"', "week": 'ex1:"ez2"', "month": 'ex1:"ez3"'}
GOOGLE_TBS = {"day": "qdr:d", "week": "qdr:w", "month": "qdr:m", "year": "qdr:y"}
START_DATE = {"day": "d", "week": "w", "month": "m", "year": "y"}


@dataclass
class Hit:
    url: str
    title: str = ""
    snippet: str = ""
    engine: str = ""


def _lang(lang: str | None) -> str:
    return (lang or "en").lower().split("-")[0]


def _query(query: str, site: str | None) -> str:
    return f"{query} site:{site}" if site else query


def _public(url: str) -> bool:
    p = urlparse(url)
    return p.scheme in ("http", "https") and bool(p.hostname) and not _private_host(p.hostname)


def safe_get(url: str, hops: int = 5, **kw):
    """GET that refuses local and private addresses, also at every redirect (a public page may redirect inward)."""
    from curl_cffi import requests

    kw.setdefault("impersonate", "chrome")
    kw.setdefault("timeout", 25)
    for _ in range(hops + 1):
        if not _public(url):
            raise ValueError(f"refusing a non-public address: {url[:80]}")
        r = requests.get(url, allow_redirects=False, **kw)
        if r.status_code not in (301, 302, 303, 307, 308) or not r.headers.get("location"):
            return r
        url = urllib.parse.urljoin(url, r.headers["location"])
    raise ValueError("too many redirects")


def _fetch_search(url: str, params: dict, retries: int = 2) -> str:
    """GET a search page with the Chrome TLS fingerprint, backing off on 429/5xx. Returns "" when blocked."""
    from curl_cffi import requests

    for attempt in range(retries + 1):
        try:
            r = requests.get(url, params=params, impersonate="chrome", timeout=25)
        except Exception as e:  # network error: one more try, then give up on this engine
            log(f"  {urlparse(url).hostname}: {e.__class__.__name__}")
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code == 200:
            return r.text
        if r.status_code in (202, 429) or r.status_code >= 500:
            time.sleep(3 * (attempt + 1))
            continue
        return ""
    return ""


# ---------------------------------------------------------------- engines


def parse_ddg(html: str) -> list[Hit]:
    """DuckDuckGo HTML or lite page -> hits. Result links are //duckduckgo.com/l/?uddg=<real url>."""
    import lxml.html

    if not html.strip():
        return []
    doc = lxml.html.fromstring(html)
    hits = []
    for a in doc.xpath("//a[contains(@class,'result__a') or contains(@class,'result-link')]"):
        href = a.get("href", "")
        real = parse_qs(urlparse(href).query).get("uddg", [href])[0]
        if real.startswith("//"):
            real = "https:" + real
        if not real.startswith("http") or "duckduckgo.com/y.js" in real:  # y.js is an ad
            continue
        snip = a.xpath(
            "ancestor::div[contains(@class,'result')][1]//*[contains(@class,'result__snippet')]"
            " | ancestor::tr[1]/following-sibling::tr[1]//td[contains(@class,'result-snippet')]"
        )
        snippet = " ".join(snip[0].text_content().split()) if snip else ""
        hits.append(Hit(real, " ".join(a.text_content().split()), snippet, "ddg"))
    return hits


def decode_bing(href: str) -> str:
    """bing.com/ck/a?...&u=a1<urlsafe base64 of the real URL> -> real URL."""
    u = parse_qs(urlparse(href).query).get("u", [""])[0]
    if u.startswith("a1"):
        b = u[2:]
        with contextlib.suppress(ValueError):
            return base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode()
    return href


def parse_bing(html: str) -> list[Hit]:
    import lxml.html

    doc = lxml.html.fromstring(html)
    hits = []
    for li in doc.xpath("//li[contains(@class,'b_algo')]"):
        a = li.xpath(".//h2/a")
        if not a:
            continue
        url = decode_bing(a[0].get("href", ""))
        p = li.xpath(".//p")
        hits.append(Hit(url, " ".join(a[0].text_content().split()), " ".join(p[0].text_content().split()) if p else "", "bing"))
    return hits


def parse_startpage(html: str) -> list[Hit]:
    import lxml.html

    doc = lxml.html.fromstring(html)
    hits = []
    for a in doc.xpath("//a[contains(@class,'result-title')]"):
        href = a.get("href", "")
        if href.startswith("http"):
            hits.append(Hit(href, " ".join(a.text_content().split()), "", "startpage"))
    return hits


def parse_google(html: str) -> list[tuple[str, str]]:
    """Google result links are /goto?url=<token>; return (path, title) pairs, resolved later by resolve_google()."""
    import lxml.html

    doc = lxml.html.fromstring(html)
    out = []
    for a in doc.xpath("//a[h3]"):
        href = a.get("href", "")
        if href.startswith("/goto?") or href.startswith("http"):
            out.append((href, " ".join(a.xpath(".//h3")[0].text_content().split())))
    return out


def resolve_google(href: str) -> str:
    """Follow Google's /goto redirect without cookies: the 302 Location is the real page."""
    if href.startswith("http"):
        return href
    from curl_cffi import requests

    r = requests.get("https://www.google.com" + href, impersonate="chrome", allow_redirects=False, timeout=15)
    return r.headers.get("location", "") if r.status_code in (301, 302, 303) else ""


class Browsers:
    """One lazily-opened Camoufox shared by the search and the article fetches of a run."""

    def __init__(self, locale: str):
        self.locale = locale
        self.stack = contextlib.ExitStack()
        self.page = None

    def get(self):
        if self.page is None:
            self.page = self.stack.enter_context(browser(self.locale))
        return self.page

    def html(self, url: str, wait_ms: int = 4000, ready: str | None = None) -> str:
        """Page HTML after load. `ready` is a selector that signals the content is there (waited for up to 15 s)."""
        page = self.get()
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        if ready:
            with contextlib.suppress(Exception):
                page.wait_for_selector(ready, timeout=15000)
        page.wait_for_timeout(wait_ms)
        return page.content()

    def close(self) -> None:
        self.stack.close()


def search_ddg(q, lang, since, offset, br):
    params = {"q": q, "kl": REGION.get(lang, "wt-wt")}
    if since in DDG_DF:
        params["df"] = DDG_DF[since]
    for attempt in range(2):  # DuckDuckGo sometimes answers 200 with an empty page when throttling: wait, ask once more
        hits = parse_ddg(_fetch_search("https://html.duckduckgo.com/html/", params))
        if hits:
            return hits
        time.sleep(5 * (attempt + 1))
    return []


def search_ddg_lite(q, lang, since, offset, br):
    params = {"q": q, "kl": REGION.get(lang, "wt-wt")}
    if since in DDG_DF:
        params["df"] = DDG_DF[since]
    return parse_ddg(_fetch_search("https://lite.duckduckgo.com/lite/", params))


def search_bing(q, lang, since, offset, br):
    mkt = MARKET.get(lang, "en-US")
    params = {"q": q, "mkt": mkt, "setlang": mkt, "cc": mkt[-2:], "first": str(offset + 1)}
    if since in BING_FILTER:
        params["filters"] = BING_FILTER[since]
    html = _fetch_search("https://www.bing.com/search", params)
    return parse_bing(html) if html else []


def search_startpage(q, lang, since, offset, br):
    params = {"query": q}
    if since in START_DATE:
        params["with_date"] = START_DATE[since]
    html = br.html("https://www.startpage.com/do/search?" + urllib.parse.urlencode(params), 1500, "a.result-title")
    return parse_startpage(html)


def search_google(q, lang, since, offset, br):
    params = {"q": q, "hl": MARKET.get(lang, "en-US"), "gl": GOOGLE_GL.get(lang, "US"), "num": "20", "start": str(offset)}
    if since in GOOGLE_TBS:
        params["tbs"] = GOOGLE_TBS[since]
    html = br.html("https://www.google.com/search?" + urllib.parse.urlencode(params), 1500, "a h3")
    if "/sorry/" in html[:3000] or "unusual traffic" in html[:20000]:
        log("  google: CAPTCHA, skipping")
        return []
    hits = []
    for href, title in parse_google(html):
        url = resolve_google(href)
        if url:
            hits.append(Hit(url, title, "", "google"))
    return hits


# Ordered by measured reliability: no browser first, browser engines only when needed. Bing is selectable
# (engines=["bing"]) but not in the default chain: to a scripted client it answers 200 with unrelated pages
# (measured: "perimenopause brain fog" returned sports and celebrity results).
ENGINES = {
    "ddg": search_ddg,
    "ddg-lite": search_ddg_lite,
    "startpage": search_startpage,
    "google": search_google,
    "bing": search_bing,
}
DEFAULT_CHAIN = ["ddg", "ddg-lite", "startpage", "google"]


def search(
    query: str,
    limit: int = 10,
    site: str | None = None,
    lang: str | None = None,
    since: str | None = None,
    engines: list[str] | None = None,
    br: Browsers | None = None,
) -> list[Hit]:
    """Run the engines in order until `limit` distinct pages are found. since: day | week | month | year."""
    lang = _lang(lang)
    q = _query(query, site)
    own = br is None
    br = br or Browsers(MARKET.get(lang, "en-US"))
    seen: dict[str, Hit] = {}
    try:
        for name in engines or DEFAULT_CHAIN:
            offset = 0
            for _page in range(3):  # at most 3 pages per engine, with a pause: search engines throttle bursts
                try:
                    got = ENGINES[name](q, lang, since, offset, br)
                except Exception as e:
                    log(f"  {name}: {e.__class__.__name__}: {str(e)[:100]}")
                    break
                new = 0
                for h in got:
                    key = h.url.split("#")[0].rstrip("/")
                    host = urlparse(h.url).hostname or ""
                    if key in seen or not _public(h.url) or any(host.endswith(d) for d in NOT_ARTICLES):
                        continue
                    seen[key] = h
                    new += 1
                log(f"  {name}: page {_page + 1} -> {len(got)} hits, {new} new ({len(seen)}/{limit})")
                if len(seen) >= limit or not new or name in ("ddg", "ddg-lite", "startpage"):
                    break  # these engines give one reliable page; bing and google can page
                offset += 10
                time.sleep(2)
            if len(seen) >= limit:
                break
    finally:
        if own:
            br.close()
    return list(seen.values())[:limit]


# ---------------------------------------------------------------- article text


def blocked(status: int, html: str) -> bool:
    head = html[:3000].lower()
    return status in BLOCK_STATUS or (len(html) < 20000 and any(c in head for c in CHALLENGE))


def fetch_html(url: str, br: Browsers | None = None) -> tuple[str, str]:
    """(html, via). via is "http" or "browser"; html is "" when both fail. Refuses private addresses."""
    if not _public(url):
        raise ValueError("only public http(s) pages")
    from curl_cffi import requests

    html = ""
    try:
        r = requests.get(url, impersonate="chrome", timeout=25, allow_redirects=True)
        if not _public(str(r.url)):
            raise ValueError("redirected to a private address")
        html = r.text
        if not blocked(r.status_code, html) and r.status_code < 400:
            return html, "http"
    except ValueError:
        raise
    except Exception as e:
        log(f"  http failed ({e.__class__.__name__}), trying the browser")
    if br is None:
        return "", "http"
    html = br.html(url, 5000)
    if blocked(200, html):
        return "", "browser"
    return html, "browser"


def meta_lang(html: str) -> str | None:
    m = re.search(r"<html[^>]*\blang=[\"']?([a-zA-Z-]{2,10})", html[:5000])
    return m.group(1) if m else None


def extract(html: str, url: str) -> dict | None:
    """Article dict from trafilatura: text, title, author, date, sitename, comments (list of str)."""
    import trafilatura

    d = trafilatura.bare_extraction(html, url=url, include_comments=True, with_metadata=True, favor_recall=True)
    if not d or not (d.text or "").strip():
        return None
    comments = [c.strip() for c in re.split(r"\n+", d.comments or "") if len(c.strip()) > 20]
    return {
        "text": d.text.strip(),
        "title": d.title,
        "author": d.author,
        "date": d.date,
        "sitename": d.sitename,
        "comments": comments,
        "lang": meta_lang(html),
    }


def wp_comments(html: str, url: str, limit: int) -> list[dict]:
    """WordPress exposes comments with author and date at /wp-json/wp/v2/comments?post=<id>. [] when not WordPress."""
    from curl_cffi import requests

    m = re.search(r"[?&]p=(\d+)['\"]", html) or re.search(r"\"postId\"\s*:\s*\"?(\d+)", html) or re.search(r"postid-(\d+)", html)
    if not m or "wp-json" not in html and "wp-content" not in html:
        return []
    origin = "{0.scheme}://{0.netloc}".format(urlparse(url))
    out: list[dict] = []
    for page in range(1, 6):
        try:
            r = requests.get(
                f"{origin}/wp-json/wp/v2/comments",
                params={"post": m.group(1), "per_page": 100, "page": page},
                impersonate="chrome",
                timeout=20,
            )
            rows = r.json() if r.status_code == 200 else []
        except Exception:
            break
        if not rows:
            break
        out += rows
        if len(rows) < 100 or len(out) >= limit:
            break
    return out[:limit]


def html_to_text(html: str) -> str:
    """HTML fragment -> plain text with paragraph breaks kept (so "<p>a</p><p>b</p>" does not become "ab")."""
    if not html or not html.strip():
        return ""
    import lxml.html

    doc = lxml.html.fromstring(f"<div>{html}</div>")
    for br in doc.xpath("//br"):
        br.tail = "\n" + (br.tail or "")
    for p in doc.xpath("//p|//div|//li|//h1|//h2|//h3|//h4|//blockquote"):
        p.tail = "\n\n" + (p.tail or "")
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", doc.text_content())).strip()


def strip_tags(s: str) -> str:
    return " ".join(html_to_text(s).split())


def article_id(url: str) -> str:
    return hashlib.sha1(url.split("#")[0].rstrip("/").encode()).hexdigest()[:12]


# People's own words, as opposed to reference pages. Measured 07/12/2026: "perimenopause" on DuckDuckGo returned
# Mayo Clinic, Cleveland Clinic and WebMD first, pages that say "you" and never "I". collect(voices=True) adds
# first-person phrasings to the query, skips reference hosts and keeps pages that speak in the first person or
# carry a comment section.
VOICE_QUERIES = {
    "en": ['"my experience"', '"my story"'],
    "pt": ['"minha experiência"', '"meu relato"'],
    "es": ['"mi experiencia"', '"mi historia"'],
    "fr": ['"mon expérience"', '"mon témoignage"'],
    "de": ['"meine Erfahrung"', '"meine Geschichte"'],
    "it": ['"la mia esperienza"', '"la mia storia"'],
}
FIRST_PERSON = {
    "en": {"i", "i'm", "i've", "i'd", "i'll", "my", "me", "myself"},
    "pt": {"eu", "meu", "minha", "meus", "minhas", "comigo", "mim"},
    "es": {"yo", "mi", "mis", "conmigo", "mío", "mía"},
    "fr": {"je", "j'ai", "moi", "mon", "ma", "mes"},
    "de": {"ich", "mein", "meine", "mir", "mich"},
    "it": {"io", "mio", "mia", "miei", "mie"},
}
REFERENCE_HOSTS = (
    "wikipedia.org",
    "britannica.com",
    "mayoclinic.org",
    "clevelandclinic.org",
    "webmd.com",
    "healthline.com",
    "medicalnewstoday.com",
    "verywellhealth.com",
    "hopkinsmedicine.org",
    "health.harvard.edu",
    "nhs.uk",
    "nih.gov",
    "who.int",
    "msdmanuals.com",
    "drauziovarella.uol.com.br",
    "tuasaude.com",
    "minhavida.com.br",
    "medlineplus.gov",
)


# First-person words per 100 words that separate accounts from reference pages. Measured 07/12/2026: personal
# stories 5.2 to 8.5; clinic, brand and doctor pages 0.6 to 2.0.
VOICE_RATE = 2.5


def _fold(text: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def mentions(text: str, query: str) -> bool:
    """The page talks about the query: one of its words (4+ letters, accents ignored) appears in it. Search
    engines loosen a query with first-person phrases and return blog front pages about anything."""
    words = [x for x in re.findall(r"\w{4,}", _fold(query)) if x not in ("site", "inurl")]
    body = _fold(text)
    return not words or any(x in body for x in words)


def first_person_rate(text: str) -> float:
    """First-person words per 100 words, in any of the known languages."""
    words = re.findall(r"[\w']+", text.lower())
    if not words:
        return 0.0
    mine = set().union(*FIRST_PERSON.values())
    return 100 * sum(x in mine for x in words) / len(words)


def is_reference_host(url: str) -> bool:
    host = (urlparse(url).hostname or "").removeprefix("www.")
    official = ("gov", "gov.br", "gov.uk", "int")
    return any(host == h or host.endswith("." + h) for h in (*official, *REFERENCE_HOSTS))


# Sites with their own collector: their pages do not extract as articles, and their own command reads them fully.
OWN_COLLECTOR_HOSTS = (
    "reddit.com",
    "youtube.com",
    "youtu.be",
    "x.com",
    "twitter.com",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
    "threads.com",
    "threads.net",
    "bsky.app",
    "t.me",
    "kwai.com",
)


def has_own_collector(url: str) -> bool:
    host = (urlparse(url).hostname or "").removeprefix("www.")
    return any(host == h or host.endswith("." + h) for h in OWN_COLLECTOR_HOSTS)


def write_article(
    w: Writer,
    url: str,
    html: str,
    via: str,
    comments: int,
    platform: str = "web",
    hit: Hit | None = None,
    extra: dict | None = None,
    published: str | None = None,
    voices_only: bool = False,
    topic: str | None = None,
) -> int:
    """Extract one page and write the article plus its comments. Returns words written (0 = nothing extractable,
    -1 = left out by voices_only: no first person and no comment section)."""
    art = extract(html, url)
    if not art or len(art["text"].split()) < 40:
        return 0
    rate = first_person_rate(art["text"])
    wp_rows = None
    if voices_only and rate < VOICE_RATE:
        # not written in the first person: worth keeping only for the people in its comment section
        wp_rows = wp_comments(html, url, comments) if comments else []
        if not wp_rows and not (comments and art["comments"]):
            return -1
    if voices_only and topic and not mentions(art["title"] + " " + art["text"], topic):
        return -1
    host = (urlparse(url).hostname or "").removeprefix("www.")
    aid = article_id(url)
    ex = {
        "engine": hit.engine if hit else None,
        "snippet": hit.snippet if hit else None,
        "words": len(art["text"].split()),
        "first_person_per_100_words": round(rate, 2),
    }
    ex.update(extra or {})
    w.write(
        Record(
            platform,
            "article",
            url,
            text=art["text"],
            id=aid,
            thread_url=url,
            thread_title=art["title"],
            author=art["author"],
            created=iso(art["date"]) or published,
            lang=art["lang"],
            community=art["sitename"] or host,
            via=via,
            extra={k: v for k, v in ex.items() if v is not None},
        )
    )
    n = 0
    if comments:
        rows = wp_rows if wp_rows is not None else wp_comments(html, url, comments)
        if rows:
            for c in rows:
                text = strip_tags((c.get("content") or {}).get("rendered", ""))
                if text:
                    w.write(
                        Record(
                            platform,
                            "comment",
                            c.get("link") or f"{url}#comment-{c.get('id')}",
                            text=text,
                            id=f"{aid}-{c.get('id')}",
                            parent_id=aid if not c.get("parent") else f"{aid}-{c['parent']}",
                            thread_url=url,
                            thread_title=art["title"],
                            author=c.get("author_name"),
                            created=c.get("date_gmt") and c["date_gmt"] + "+00:00",
                            lang=art["lang"],
                            community=art["sitename"] or host,
                            via="wp-rest",
                        )
                    )
                    n += 1
        else:
            for i, text in enumerate(art["comments"][:comments]):
                w.write(
                    Record(
                        platform,
                        "comment",
                        f"{url}#comment-{i}",
                        text=text,
                        id=f"{aid}-c{i}",
                        parent_id=aid,
                        thread_url=url,
                        thread_title=art["title"],
                        lang=art["lang"],
                        community=art["sitename"] or host,
                        via=via,
                    )
                )
                n += 1
    log(f"  {host}: {len(art['text'].split())} words, {n} comments")
    return len(art["text"].split())


def collect_urls(w: Writer, urls: list[str], comments: int = 100, br: Browsers | None = None, platform: str = "web") -> None:
    own = br is None
    br = br or Browsers("en-US")
    try:
        for url in urls:
            try:
                html, via = fetch_html(url, br)
                if not html or not write_article(w, url, html, via, comments, platform):
                    log(f"  skipped {url}: no readable text")
            except Exception as e:
                log(f"  skipped {url}: {e.__class__.__name__}: {str(e)[:120]}")
            time.sleep(1)
    finally:
        if own:
            br.close()


def collect(
    w: Writer,
    query: str,
    limit: int = 10,
    comments: int = 100,
    site: str | None = None,
    lang: str | None = None,
    since: str | None = None,
    engines: list[str] | None = None,
    voices: bool = True,
) -> None:
    """Search the web for `query` and write each page's text (and blog comments). site="example.com" restricts to
    a domain; lang="en"|"pt"|...; since="day"|"week"|"month"|"year". voices=True (default) looks for people's own
    accounts (first-person phrasings, no reference sites, first person or comments required); voices=False keeps
    whatever the search returns."""
    br = Browsers(MARKET.get(_lang(lang), "en-US"))
    try:
        queries = [query]
        if voices:
            queries = [f"{query} {extra}" for extra in VOICE_QUERIES.get(_lang(lang), VOICE_QUERIES["en"])] + [query]
        hits: list[Hit] = []
        for q in queries:
            if len(hits) >= 3 * limit:
                break
            for h in search(q, 3 * limit if voices else limit, site, lang, since, engines, br):
                if all(h.url != x.url for x in hits) and not (voices and (is_reference_host(h.url) or has_own_collector(h.url))):
                    hits.append(h)
        log(f"web: {len(hits)} candidate pages for {query!r}")
        written = 0
        for h in hits:
            if written >= limit:
                break
            try:
                html, via = fetch_html(h.url, br)
                n = write_article(w, h.url, html, via, comments, "web", h, voices_only=voices, topic=query) if html else 0
                if n > 0:
                    written += 1
                elif n < 0:
                    log(f"  left out {h.url}: not a personal account about {query!r}")
                else:
                    log(f"  skipped {h.url}: no readable text")
            except Exception as e:
                log(f"  skipped {h.url}: {e.__class__.__name__}: {str(e)[:120]}")
            time.sleep(1)
        log(f"web: {written} pages written")
    finally:
        br.close()


# ---------------------------------------------------------------- whole sites


def sitemap_urls(origin: str, cap: int) -> list[str]:
    """Page URLs from robots.txt / sitemap.xml / wp-sitemap.xml (index files followed, a few fetches at most).
    trafilatura's own sitemap_search was not used: it hung for over a minute on a WordPress blog (measured)."""
    from curl_cffi import requests

    def get(u: str) -> str:
        try:
            r = requests.get(u, impersonate="chrome", timeout=15)
            return r.text if r.status_code == 200 else ""
        except Exception:
            return ""

    todo = re.findall(r"(?im)^sitemap:\s*(\S+)", get(origin + "/robots.txt"))
    todo += [origin + p for p in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")]
    pages: list[str] = []
    seen: set[str] = set()
    while todo and len(seen) < 8 and len(pages) < cap:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        body = get(sm)
        locs = re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", body)
        if "<sitemapindex" in body:
            # post sitemaps first: pages/categories/tags hold few articles
            todo = sorted(locs, key=lambda u: ("post" not in u and "article" not in u, u)) + todo
        else:
            pages += locs
    return pages


def site_urls(url: str, limit: int) -> list[str]:
    """Article URLs of a whole site: sitemap first, then the feed, then trafilatura's focused crawler."""
    from trafilatura.spider import focused_crawler

    origin = "{0.scheme}://{0.netloc}".format(urlparse(url))
    found = sitemap_urls(origin, limit * 3)
    found = [u for u in found if not u.lower().endswith(SKIP_EXT) and _public(u)]
    if len(found) < limit:
        from . import feeds

        for f in feeds.discover(url)[:2]:
            with contextlib.suppress(Exception):
                found += [e["link"] for e in feeds.parse_feed(f, limit * 2) if e.get("link")]
    if len(found) < limit:
        with contextlib.suppress(Exception):
            _, known = focused_crawler(origin, max_seen_urls=limit * 3, max_known_urls=limit * 10)
            found += list(known)
    uniq = list(dict.fromkeys(u for u in found if _public(u)))
    # Posts have longer paths than section pages (/blog/ or /about/): try them first.
    uniq.sort(key=lambda u: -len(urlparse(u).path.strip("/").split("/")[-1]))
    return uniq[:limit]


def crawl_site(w: Writer, url: str, limit: int = 30, comments: int = 100) -> None:
    """Read a whole blog or site: discover its posts (sitemap, feed, crawler) and write each one."""
    urls = site_urls(url, limit * 2)  # discovery returns some non-articles; stop at `limit` extracted pages
    log(f"crawl {url}: {len(urls)} candidate pages")
    br = Browsers("en-US")
    done = 0
    try:
        for u in urls:
            if done >= limit:
                break
            try:
                html, via = fetch_html(u, br)
                if html and write_article(w, u, html, via, comments, "web", extra={"crawl": url}):
                    done += 1
            except Exception as e:
                log(f"  skipped {u}: {e.__class__.__name__}: {str(e)[:120]}")
            time.sleep(1)
    finally:
        br.close()
