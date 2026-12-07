"""Any forum: Discourse through its public JSON, every other engine through its HTML, discovery through web search.

Measured 07/12/2026 (Brazilian residential IP):
- Discourse (discuss.python.org, forum.cursor.com): /search.json?q= and /t/<id>.json answer logged out; a topic
  carries the first 20 posts and the full list of post ids, the rest comes from /t/<id>/posts.json?post_ids[]=.
- Cloudflare-fronted forums split in two: xenforo.com/community answers curl_cffi (chrome TLS) with 200, while
  Mumsnet and menopausematters.co.uk answer 403 to curl_cffi and to plain HTTP. Camoufox passes Mumsnet after a
  ~10 s "Just a moment" wait; menopausematters.co.uk never left the challenge in 25 s, so it is skipped (logged).
- Forum search pages (phpBB search.php, XenForo /search/) need a login or a CSRF POST, so for those engines
  discovery goes through a web search with `site:<host>`. DuckDuckGo's HTML endpoint answers GET with results and
  POST with an "anomaly" captcha page; after a few queries it answers HTTP 202 with no results to a plain client,
  and then the same URL opened in Camoufox still returns them. Bing (ignores `site:` from this IP) and Startpage
  (no parseable results) were tried and dropped.
- Engines: phpBB, XenForo 2, Invision, vBulletin 3/4/5, Flarum (public JSON:API) and Mumsnet (own markup) have a
  selector profile; anything else falls back to the schema.org DiscussionForumPosting JSON-LD, then to nothing.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import ExitStack
from datetime import UTC, datetime
from urllib.parse import urljoin, urlparse

from . import __version__
from .common import Record, Writer, browser, log

UA = f"social-listen/{__version__} (research tool)"
CHROME_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
CHALLENGE = ("Just a moment", "Attention Required", "Verify you are human", "Access denied", "Verifying", "Loading http")
PAGES_CAP = 40  # hard cap on result pages per thread
SKIP_HOSTS = (
    "reddit.com",
    "redditmedia.com",
    "youtube.com",
    "facebook.com",
    "twitter.com",
    "x.com",
    "instagram.com",
    "tiktok.com",
    "wikipedia.org",
)


# ---------- plumbing ----------


def http_get(url: str, tries: int = 3, headers: dict | None = None, impersonate: bool = True) -> tuple[int, str]:
    """GET -> (status, text). curl_cffi (chrome TLS) when installed, urllib otherwise. Retries 429/5xx with backoff."""
    from .web import _public, safe_get

    if not _public(url):  # thread URLs come from search results and the command line: never fetch inward
        return 0, "refusing a non-public address"
    status, text = 0, ""
    for i in range(tries):
        try:
            if impersonate:
                try:
                    r = safe_get(url, timeout=30, headers=headers or {})
                    status, text = r.status_code, r.text
                except ImportError:
                    impersonate = False
                    continue
            else:
                req = urllib.request.Request(
                    url, headers={"User-Agent": CHROME_UA, "Accept-Encoding": "identity", **(headers or {})}
                )
                with urllib.request.urlopen(req, timeout=30) as r:
                    status, text = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            status, text = exc.code, exc.read()[:200].decode("utf-8", "replace")
        except Exception as exc:  # network error: retry
            status, text = 0, str(exc)
        if status in (429, 500, 502, 503, 504, 0) and i < tries - 1:
            time.sleep(2 * (i + 1))
            continue
        break
    return status, text


def http_json(url: str, tries: int = 3, headers: dict | None = None):
    """GET and parse JSON; None on any failure (the caller logs what it was doing)."""
    status, text = http_get(url, tries, {"Accept": "application/json", **(headers or {})})
    if status != 200:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


class Pages:
    """HTML reader: curl_cffi first, the stealth browser when the site answers a challenge or 403.
    The browser is opened once, lazily, and shared by every page of the run."""

    def __init__(self, stack: ExitStack, locale: str = "en-GB"):
        self.stack, self.locale, self.page, self.use_browser = stack, locale, None, set()

    def _browser_get(self, url: str) -> str:
        if self.page is None:
            self.page = self.stack.enter_context(browser(self.locale))
        self.page.goto(url, wait_until="domcontentloaded")
        for _ in range(10):  # Cloudflare's interstitial clears itself in ~10 s on friendly pages
            self.page.wait_for_timeout(3000)
            if not any(c in self.page.title() for c in CHALLENGE):
                break
        self.page.wait_for_timeout(1500)
        title = self.page.title()
        if any(c in title for c in CHALLENGE):
            raise RuntimeError(f"still behind a challenge ({title})")
        return self.page.content()

    def get(self, url: str) -> str:
        host = urlparse(url).netloc
        if host not in self.use_browser:
            status, text = http_get(url)
            if status == 200 and not any(c in text[:3000] for c in CHALLENGE):
                return text
            if status not in (200, 202, 403, 503):
                raise RuntimeError(f"HTTP {status}")
            self.use_browser.add(host)
        return self._browser_get(url)


def html_text(html: str, drop_quotes: bool = True) -> str:
    """HTML fragment -> plain text with paragraph breaks. Quoted replies are dropped: they repeat another post."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html or "", "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    if drop_quotes:
        for t in soup.select("blockquote, aside.quote, .bbCodeBlock--quote, .ipsQuote"):
            t.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for p in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4"]):
        p.append("\n\n" if p.name == "p" else "\n")
    text = soup.get_text()
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse_date(s: str | None) -> str | None:
    """ISO strings pass through; 'dd/mm/yyyy hh:mm' (Mumsnet) is read day-first."""
    if not s:
        return None
    s = s.strip()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?", s)
    if m:
        d, mo, y, hh, mm = m.groups()
        return datetime(int(y), int(mo), int(d), int(hh or 0), int(mm or 0), tzinfo=UTC).isoformat()
    return s


THREADISH = re.compile(
    r"/(threads?|topics?|t|d|discussion|viewtopic|showthread|talk)[/.]|viewtopic\.php|showthread\.php|[?&]t=\d", re.I
)


# A single thread, as opposed to a board or a forum's front page (measured 07/12/2026: web search for
# "perimenopause forum" returned mostly listings such as mumsnet.com/talk/menopause and */forum).
THREAD_URL = re.compile(
    r"/(?:threads?|topics?|discussion|post)/[^/?#]{3,}"  # XenForo, Invision, Inspire, many CMS forums
    r"|/(?:t|d)/[^/?#]+/\d+|/(?:t|d)/\d+"  # Discourse, Flarum
    r"|/talk/[\w-]+/\d+"  # Mumsnet
    r"|viewtopic\.php\?.*\bt=\d|showthread\.php|[?&](?:t|topic|threadid)=\d",  # phpBB, vBulletin, SMF
    re.I,
)


def is_thread(url: str) -> bool:
    return bool(THREAD_URL.search(url))


def thread_links(html: str, page_url: str, query: str, cap: int) -> list[str]:
    """Threads linked from a listing page on the same site, those whose link mentions the query first."""
    host = urlparse(page_url).netloc
    words = [x for x in re.findall(r"\w{4,}", query.lower())]
    scored: dict[str, int] = {}
    for href, label in re.findall(r'<a\b[^>]*?href="([^"#]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        u = urljoin(page_url, href.replace("&amp;", "&"))
        if urlparse(u).netloc != host or u.rstrip("/") == page_url.rstrip("/") or not is_thread(u):
            continue
        text = (u + " " + re.sub(r"<[^>]+>", " ", label)).lower()
        scored[u] = max(scored.get(u, 0), sum(x in text for x in words))
    return [u for u, _ in sorted(scored.items(), key=lambda kv: -kv[1])][:cap]


def _clean_results(urls: list[str], limit: int) -> list[str]:
    """Drop big social sites and duplicates; URLs that look like a forum thread come first."""
    out: list[str] = []
    for url in urls:
        if url.startswith("http") and url not in out and not any(h in urlparse(url).netloc for h in SKIP_HOSTS):
            out.append(url)
    out.sort(key=lambda u: 0 if THREADISH.search(u) else 1)
    return out[:limit]


def web_search(query: str, limit: int = 20, pages: Pages | None = None) -> list[str]:
    """Result URLs for a query from DuckDuckGo's HTML endpoint (GET only: POST returns an anomaly captcha).
    After a handful of queries DuckDuckGo answers HTTP 202 with no results to a plain client; the stealth browser
    still gets them, so `pages` is the fallback. Bing and Startpage were tried and ignore `site:` or hide results."""
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote_plus(query)
    status, text = http_get(url)
    hrefs = re.findall(r'class="result__a" href="([^"]+)"', text)
    if not hrefs and pages is not None:
        log(f"  duckduckgo: HTTP {status} without results; retrying in the browser")
        hrefs = re.findall(r'class="result__a" href="([^"]+)"', pages._browser_get(url))
    links = []
    for href in hrefs:
        m = re.search(r"uddg=([^&]+)", href)
        links.append(urllib.parse.unquote(m.group(1)) if m else href)
    return _clean_results(links, limit)


# ---------- engine profiles (HTML) ----------

PROFILES: dict[str, dict] = {
    "phpbb": {
        "post": "div.post",
        "body": ".postbody .content, .content",
        "author": ".postprofile .username, .postprofile .username-coloured, p.author .username, p.author .username-coloured",
        "date": "p.author time, time",
        "title": "h2.topic-title a, h2 a, h3.first a",
        "next": "li.next a, a.right-box.right, a[rel=next]",
    },
    "xenforo": {
        "post": "article.message--post, article.message",
        "body": ".bbWrapper",
        "author": None,  # data-author on the article
        "date": "time.u-dt, time",
        "title": "h1.p-title-value",
        "next": "a.pageNav-jump--next, a[rel=next]",
        "score": ".reactionsBar .reactionSummary bdi, .js-reactionsList a",
    },
    "invision": {
        "post": "article.cPost, article[id^=elComment_]",
        "body": "[data-role=commentContent]",
        "author": "aside .cAuthorPane_author a, .cAuthorPane_author, [itemprop=name]",
        "date": "time",
        "title": "h1.ipsType_pageTitle, h1",
        "next": "li.ipsPagination_next a, a[rel=next]",
        "score": "[data-ipsReaction-count], .ipsReact_reactCount",
    },
    "vbulletin": {
        "post": "li.postbit, li.postcontainer, .b-post, div.postbit",
        "body": "blockquote.postcontent, .postbody .content, .js-post__content-text, .b-post__content, .post_message",
        "author": "a.username, .username strong, .author .author-name, .b-userinfo__username",
        "date": ".date, time, .b-post__timestamp",
        "title": "h1 span.threadtitle, h1.threadtitle, h1, .b-post__title",
        "next": "a[rel=next], a.js-pagenav-next-button",
    },
    "generic": {  # best effort for engines without a profile: schema.org microdata and common class names
        "post": "[itemtype*=Comment], [itemtype*=DiscussionForumPosting], li[id^=post], div[id^=post], "
        "li[id^=comment], div[id^=comment], article[id], div.comment, div.post",
        "body": "[itemprop=text], [itemprop=articleBody], .post-content, .post-body, .comment-body, .message-body, .content",
        "author": "[itemprop=author], .author, .username, .user-name",
        "date": "time, [itemprop=datePublished]",
        "title": "h1",
        "next": "a[rel=next]",
    },
    "mumsnet": {
        "post": "[data-reply-id]",
        "body": ".post-body",
        "author": None,  # x-data carries username: '...'
        "date": ".font-bold span",
        "title": "h1",
        "next": "a[rel=next], a[aria-label*=Next], a[href*='?page=']",
    },
}


def detect_engine(url: str, html: str) -> str | None:
    host = urlparse(url).netloc
    if "mumsnet.com" in host:
        return "mumsnet"
    if re.search(r'name="generator" content="Discourse', html) or "data-discourse-setup" in html:
        return "discourse"
    if "flarum" in html[:20000].lower() and ("/api/discussions" in html or 'id="flarum' in html):
        return "flarum"
    if 'id="XF"' in html or "data-xf-" in html[:5000] or "XenForo" in html[:20000]:
        return "xenforo"
    if "ipsLayout" in html or "ips4" in html[:20000] or "invisioncommunity" in html[:20000].lower():
        return "invision"
    if re.search(r"phpbb|phpBB", html[:60000]) or 'class="post bg' in html:
        return "phpbb"
    if re.search(r"vBulletin|vbulletin", html[:60000]):
        return "vbulletin"
    return None


def _select_text(el, selector: str | None) -> str | None:
    if not selector:
        return None
    hit = el.select_one(selector)
    return hit.get_text(" ", strip=True) if hit else None


def parse_thread_html(html: str, url: str, engine: str) -> dict:
    """One page of a thread -> {title, posts: [{id, author, created, text, score}], next}."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    prof = PROFILES[engine]
    title = _select_text(soup, prof["title"]) or (soup.title.get_text(strip=True) if soup.title else "")
    posts: list[dict] = []
    nodes = soup.select(prof["post"])
    # nested matches (a quote inside a post matching the same selector) would double count
    nodes = [n for n in nodes if not any(p in nodes for p in n.parents)]
    for i, el in enumerate(nodes):
        body = el.select_one(prof["body"])
        if body is None:
            continue
        text = html_text(str(body))
        if not text:
            continue
        author = _select_text(el, prof["author"])
        if engine == "xenforo":
            author = el.get("data-author")
        elif engine == "mumsnet":
            author = (
                el.get("data-block-username") or (re.search(r"username:\s*'([^']*)'", el.get("x-data", "")) or [None, None])[1]
            )
        t = el.select_one(prof["date"]) if prof["date"] else None
        created = (t.get("datetime") or t.get("title") or t.get_text(" ", strip=True)) if t else None
        pid = el.get("data-reply-id") or el.get("id") or el.get("data-commentid") or str(i)
        score = None
        if prof.get("score"):
            counts = [_int(re.sub(r"\D", "", e.get_text())) for e in el.select(prof["score"])]
            score = next((c for c in counts if c is not None), None)
        posts.append(
            {
                "id": re.sub(r"^(?:js-post-|elComment_|reply-body-)", "", pid),
                "author": author,
                "created": parse_date(created),
                "text": text,
                "score": score,
            }
        )
    nxt = None
    if engine == "mumsnet":  # numbered links only: take the one for the page after this one
        cur = int((re.search(r"[?&]page=(\d+)", url) or [0, 1])[1])
        for a in soup.select("a[href*='page=']"):
            m = re.search(r"[?&]page=(\d+)", a["href"])
            if m and int(m.group(1)) == cur + 1:
                nxt = urljoin(url, a["href"])
                break
        return {"title": title, "posts": posts, "next": nxt}
    for a in soup.select(prof["next"]):
        href = a.get("href")
        if href and not href.startswith("#") and urljoin(url, href) != url:
            nxt = urljoin(url, href)
            break
    return {"title": title, "posts": posts, "next": nxt}


def parse_jsonld_thread(html: str) -> dict | None:
    """Fallback for unknown engines: schema.org DiscussionForumPosting with optional comment list."""
    for m in re.finditer(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", html, re.S):
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        for d in data if isinstance(data, list) else [data]:
            if isinstance(d, dict) and d.get("@type") in ("DiscussionForumPosting", "QAPage"):
                main = d.get("mainEntity", d)
                posts = [
                    {
                        "id": "op",
                        "author": (main.get("author") or {}).get("name") if isinstance(main.get("author"), dict) else None,
                        "created": main.get("datePublished"),
                        "text": main.get("articleBody") or main.get("text") or "",
                        "score": None,
                    }
                ]
                for c in main.get("comment") or []:
                    posts.append(
                        {
                            "id": c.get("@id") or c.get("url"),
                            "author": (c.get("author") or {}).get("name"),
                            "created": c.get("datePublished"),
                            "text": c.get("text") or "",
                            "score": None,
                        }
                    )
                return {
                    "title": main.get("headline") or main.get("name") or "",
                    "posts": [p for p in posts if p["text"]],
                    "next": None,
                }
    return None


# ---------- writing ----------


def write_posts(w: Writer, thread_url: str, title: str, posts: list[dict], community: str, via: str, comments: int) -> int:
    """First post is the thread's `post`, the others its `comment`s (parent = first post unless the post names one)."""
    if not posts:
        return 0
    first = posts[0]
    first_id = f"{community}:{first['id']}"
    w.write(
        Record(
            "forum",
            "post",
            thread_url,
            text=(title + "\n\n" + first["text"]).strip(),
            id=first_id,
            thread_url=thread_url,
            thread_title=title,
            author=first.get("author"),
            created=first.get("created"),
            score=first.get("score"),
            replies=len(posts) - 1,
            community=community,
            via=via,
        )
    )
    n = 0
    for p in posts[1 : comments + 1]:
        n += 1
        w.write(
            Record(
                "forum",
                "comment",
                p.get("url") or thread_url,
                text=p["text"],
                id=f"{community}:{p['id']}",
                parent_id=f"{community}:{p['parent']}" if p.get("parent") else first_id,
                thread_url=thread_url,
                thread_title=title,
                author=p.get("author"),
                created=p.get("created"),
                score=p.get("score"),
                community=community,
                via=via,
            )
        )
    return n


# ---------- Discourse ----------


def discourse_base(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


_DISCOURSE: dict[str, bool] = {}


def is_discourse(base: str) -> bool:
    """Discourse answers /about.json logged out with an `about.stats` block; other engines answer HTML or 404."""
    if base not in _DISCOURSE:
        d = http_json(base + "/about.json", tries=2)
        _DISCOURSE[base] = isinstance(d, dict) and isinstance(d.get("about"), dict) and "stats" in d["about"]
    return _DISCOURSE[base]


def discourse_search(base: str, query: str, limit: int) -> list[int]:
    ids: list[int] = []
    for page in range(1, 6):
        d = http_json(f"{base}/search.json?q={urllib.parse.quote(query)}&page={page}")
        if not d:
            break
        topics = d.get("topics") or []
        for t in topics:
            if t["id"] not in ids:
                ids.append(t["id"])
        if len(ids) >= limit or not (d.get("grouped_search_result") or {}).get("more_full_page_results"):
            break
        time.sleep(1)
    return ids[:limit]


def discourse_posts(base: str, topic_id: int, comments: int) -> tuple[dict, list[dict]] | None:
    d = http_json(f"{base}/t/{topic_id}.json")
    if not d:
        return None
    posts = list(d["post_stream"]["posts"])
    have = {p["id"] for p in posts}
    todo = [i for i in d["post_stream"].get("stream", []) if i not in have][:comments]
    for k in range(0, len(todo), 20):
        chunk = todo[k : k + 20]
        q = "&".join(f"post_ids[]={i}" for i in chunk)
        more = http_json(f"{base}/t/{topic_id}/posts.json?{q}")
        if more:
            posts += more["post_stream"]["posts"]
        time.sleep(0.7)
    return d, sorted(posts, key=lambda p: p["post_number"])


def discourse_thread(w: Writer, base: str, topic_id: int, comments: int) -> int | None:
    got = discourse_posts(base, topic_id, comments)
    if not got:
        return None
    meta, raw = got
    host = urlparse(base).netloc
    url = f"{base}/t/{meta.get('slug', 't')}/{topic_id}"
    by_number = {p["post_number"]: p["id"] for p in raw}
    shaped = []
    for p in raw:
        likes = next((a.get("count") for a in p.get("actions_summary", []) if a.get("id") == 2), 0)
        shaped.append(
            {
                "id": p["id"],
                "author": p.get("username"),
                "created": p.get("created_at"),
                "text": html_text(p.get("cooked", "")),
                "score": likes or p.get("like_count") or 0,
                "url": f"{url}/{p['post_number']}",
                "parent": by_number.get(p.get("reply_to_post_number")) if p.get("reply_to_post_number") else None,
            }
        )
    shaped = [s for s in shaped if s["text"]]
    return write_posts(w, url, meta.get("title", ""), shaped, host, "discourse-api", comments) if shaped else 0


# ---------- Flarum (public JSON:API) ----------


def flarum_thread(w: Writer, url: str, comments: int) -> int | None:
    base = discourse_base(url)
    m = re.search(r"/d/(\d+)", url)
    if not m:
        return None
    did = m.group(1)
    d = http_json(f"{base}/api/discussions/{did}")
    if not d:
        return None
    title = d["data"]["attributes"].get("title", "")
    posts: list[dict] = []
    for offset in range(0, comments + 1, 50):  # /api/posts pages by offset, 50 at most
        pd = http_json(f"{base}/api/posts?filter[discussion]={did}&sort=number&page[limit]=50&page[offset]={offset}&include=user")
        if not pd or not pd.get("data"):
            break
        users = {u["id"]: u["attributes"].get("username") for u in pd.get("included", []) if u["type"] == "users"}
        for p in pd["data"]:
            a = p["attributes"]
            if a.get("contentType") != "comment":
                continue
            uid = ((p.get("relationships", {}).get("user") or {}).get("data") or {}).get("id")
            posts.append(
                {
                    "id": p["id"],
                    "author": users.get(uid),
                    "created": a.get("createdAt"),
                    "text": html_text(a.get("contentHtml") or ""),
                    "score": a.get("likesCount"),
                }
            )
        if len(pd["data"]) < 50 or len(posts) > comments:
            break
        time.sleep(0.7)
    return write_posts(w, url, title, [p for p in posts if p["text"]], urlparse(url).netloc, "flarum-api", comments)


# ---------- generic HTML forums ----------


def html_thread(w: Writer, pages: Pages, url: str, comments: int) -> int | None:
    html = pages.get(url)
    engine = detect_engine(url, html)
    if engine == "discourse":
        m = re.search(r"/t/(?:[^/]+/)?(\d+)", url)
        return discourse_thread(w, discourse_base(url), int(m.group(1)), comments) if m else None
    if engine == "flarum":
        return flarum_thread(w, url, comments)
    collected: list[dict] = []
    title, seen_pages, page_url = "", set(), url
    for _ in range(PAGES_CAP):
        if engine in PROFILES:
            parsed = parse_thread_html(html, page_url, engine)
        else:
            parsed = parse_jsonld_thread(html) or parse_thread_html(html, page_url, "generic")
        title = title or parsed["title"]
        collected += parsed["posts"]
        seen_pages.add(page_url)
        nxt = parsed["next"]
        if len(collected) > comments or not nxt or nxt in seen_pages:
            break
        time.sleep(1.5)
        page_url = nxt
        html = pages.get(page_url)
    if not collected:
        # an engine without a profile: keep what an article extractor finds (the opening post and the replies
        # it recognizes as comments) rather than nothing
        from .web import extract

        d = extract(html, url)
        if not d:
            log(f"  no posts parsed ({engine or 'unknown engine'}): {url}")
            return None
        title = title or d.get("title") or ""
        collected = [{"id": "0", "text": d["text"], "author": d.get("author"), "created": d.get("date")}]
        collected += [{"id": str(i), "text": c} for i, c in enumerate(d["comments"], 1)]
        return write_posts(w, url, title, collected, urlparse(url).netloc, "extractor", comments)
    for i, p in enumerate(collected):
        p.setdefault("parent", None)
        p["id"] = p["id"] if p["id"] not in {q["id"] for q in collected[:i]} else f"{p['id']}-{i}"
    return write_posts(
        w,
        url,
        title,
        collected,
        urlparse(url).netloc,
        "browser" if urlparse(url).netloc in pages.use_browser else "html",
        comments,
    )


def _discourse_url_ids(url: str) -> int | None:
    m = re.search(r"/t/(?:[^/]+/)?(\d+)(?:/\d+)?/?(?:[?#].*)?$", url)
    return int(m.group(1)) if m else None


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    """Thread URLs from any forum; the engine is detected from the page (Discourse and Flarum go through their JSON)."""
    with ExitStack() as stack:
        pages = Pages(stack)
        for url in urls:
            try:
                tid = _discourse_url_ids(url)
                n = None
                if tid and is_discourse(discourse_base(url)):
                    n = discourse_thread(w, discourse_base(url), tid, comments)
                else:
                    n = html_thread(w, pages, url, comments)
                if n is None:
                    log(f"  skipped {url}: nothing readable")
                else:
                    log(f"  {url}: {n} replies")
            except Exception as exc:
                log(f"  skipped {url}: {exc}")
            time.sleep(1)


def collect(w: Writer, query: str, limit: int = 10, comments: int = 100, forums: list[str] | None = None, **_) -> None:
    """Threads about `query`. With forums=[base urls]: Discourse bases use their own search, other bases use
    DuckDuckGo `site:host`. Without forums: DuckDuckGo finds forum threads anywhere on the web."""
    with ExitStack() as stack:
        pages = Pages(stack)
        targets: list[str] = []
        for base in forums or []:
            base = base.rstrip("/")
            if is_discourse(discourse_base(base)):
                ids = discourse_search(discourse_base(base), query, limit)
                log(f"  {base}: {len(ids)} topics (discourse search)")
                for tid in ids:
                    try:
                        n = discourse_thread(w, discourse_base(base), tid, comments)
                        log(f"  topic {tid}: {n} replies")
                    except Exception as exc:
                        log(f"  skipped topic {tid}: {exc}")
                    time.sleep(0.5)
            elif "mumsnet.com" in base:
                # Mumsnet's own search needs a session; a board page lists its newest threads logged out
                html = pages.get(base)
                found = []
                for href in re.findall(r'href="((?:https://www\.mumsnet\.com)?/talk/[\w_-]+/\d+-[^"#?]+)"', html):
                    u = urljoin("https://www.mumsnet.com", href)
                    if u not in found and (not query or query.lower().split()[0] in u.lower()):
                        found.append(u)
                log(f"  {base}: {len(found)} threads matching {query!r} in the board's listing")
                targets += found
            else:
                host = urlparse(base).netloc or base
                scope = host + urlparse(base).path.rstrip("/")  # site:host/community keeps results inside the forum
                found = web_search(f"site:{scope} {query}", limit * 2, pages)
                log(f"  {host}: {len(found)} threads (web search site:)")
                targets += found
        if not forums:
            for q in (f"{query} forum", f"{query} forum OR inurl:thread"):
                for u in web_search(q, limit * 2, pages):
                    if u not in targets:
                        targets.append(u)
                if len(targets) >= limit:
                    break
            log(f"  discovery: {len(targets)} candidate pages")
        done, queue, seen = 0, list(targets), set(targets)
        while queue and done < limit:
            url = queue.pop(0)
            if not is_thread(url) and _discourse_url_ids(url) is None:
                # a board or a forum's front page: follow its threads instead of reading it as one
                try:
                    links = [u for u in thread_links(pages.get(url), url, query, 5) if u not in seen]
                except Exception as exc:
                    log(f"  skipped {url}: {exc}")
                    continue
                if links:
                    log(f"  {url}: listing, {len(links)} threads to read")
                    seen.update(links)
                    queue[0:0] = links
                    continue
                # no thread links: an unfamiliar URL scheme, so read the page itself as a thread
            try:
                tid = _discourse_url_ids(url)
                n = (
                    discourse_thread(w, discourse_base(url), tid, comments)
                    if tid and is_discourse(discourse_base(url))
                    else html_thread(w, pages, url, comments)
                )
                if n is not None:
                    done += 1
                    log(f"  {url}: {n} replies")
            except Exception as exc:
                log(f"  skipped {url}: {exc}")
            time.sleep(1.5)
