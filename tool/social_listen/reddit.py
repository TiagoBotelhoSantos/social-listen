"""Reddit: find threads with the real Reddit search (stealth browser), read every comment from
the Arctic Shift archive, and fall back to the browser when the archive does not have the thread.

Measured 07/12/2026 (Brazilian residential IP):
- Reddit's own .json API and RSS answer 403/404 without an approved app; new apps are no longer granted.
- Reddit search opened cold says "blocked by network security"; visiting a subreddit first lets it
  through (2/2 cold blocked, 2/2 warmed ok).
- The browser reads ~90% of a thread's comments (48 of 53); Arctic Shift's tree returned all 53.
- With a pt-BR browser locale Reddit machine-translates English threads, so the browser runs in en-US.
- Arctic Shift keyword search on very active subreddits times out with `query`; `title` works.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

from . import __version__
from .common import GONE, Record, Writer, browser, iso, log

ARCTIC = "https://arctic-shift.photon-reddit.com/api"
UA = f"social-listen/{__version__} (research tool)"

COMMENTS_JS = """els => els.map(e => ({
  id: e.getAttribute('thingid'), parent: e.getAttribute('parentid'),
  author: e.getAttribute('author'), score: e.getAttribute('score'), created: e.getAttribute('created'),
  text: (([...e.querySelectorAll('[slot=comment]')]
           .find(x => x.closest('shreddit-comment') === e)||{}).innerText||'').trim()}))"""

POST_JS = """e => ({title: e.getAttribute('post-title'), comments: e.getAttribute('comment-count'),
  score: e.getAttribute('score'), created: e.getAttribute('created-timestamp'), author: e.getAttribute('author'),
  sub: e.getAttribute('subreddit-prefixed-name'),
  body: ((e.querySelector('[slot=text-body]')||{}).innerText||'').trim()})"""


def arctic(path: str, params: dict, tries: int = 3):
    """GET an Arctic Shift endpoint. The server answers 422 "Timeout. Maybe slow down a bit" when busy
    (often, measured 07/12/2026); the same query usually passes a few seconds later or in a narrower
    date window, so callers keep windows small."""
    url = f"{ARCTIC}/{path}?{urllib.parse.urlencode(params)}"
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.load(r)
            if data.get("error"):
                raise RuntimeError(data["error"])
            return data.get("data") or []
        except urllib.error.HTTPError as exc:
            err = exc.read()[:120].decode(errors="replace")
            log(f"  arctic-shift {path}: HTTP {exc.code} {err} (try {i + 1}/{tries})")
        except (urllib.error.URLError, RuntimeError, TimeoutError, json.JSONDecodeError) as exc:
            log(f"  arctic-shift {path}: {exc} (try {i + 1}/{tries})")
        time.sleep(3 * (i + 1))
    return None


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def post_id(url: str) -> str | None:
    m = re.search(r"/comments/([a-z0-9]+)", url)
    return m.group(1) if m else None


# ---------- discovery ----------


def warm(page, sub: str | None = None) -> None:
    page.goto(f"https://www.reddit.com/r/{sub or 'AskWomen'}/", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)


def search_threads(page, term: str, sub: str | None, limit: int) -> list[str]:
    base = f"https://www.reddit.com/r/{sub}" if sub else "https://www.reddit.com"
    page.goto(f"{base}/search/?q={urllib.parse.quote(term)}&type=posts&sort=relevance", wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    if "blocked by network security" in page.inner_text("body"):
        log("  reddit search blocked; warming up again")
        warm(page, sub)
        page.goto(page.url, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
    seen: list[str] = []
    for _ in range(max(2, limit // 8)):
        hrefs = page.eval_on_selector_all("a[href*='/comments/']", "els => els.map(e => e.getAttribute('href'))")
        for h in hrefs:
            m = re.match(r"(?:https://www\.reddit\.com)?(/r/[^/]+/comments/[a-z0-9]+/[^/?]*/?)", h or "")
            if m and m.group(1) not in seen:
                seen.append(m.group(1))
        if len(seen) >= limit:
            break
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(1500)
    return seen[:limit]


# ---------- reading a thread ----------


def _walk(nodes, out):
    for n in nodes or []:
        if n.get("kind") != "t1":
            continue
        d = n["data"]
        out.append(d)
        r = d.get("replies")
        if isinstance(r, dict):
            _walk(r.get("data", {}).get("children"), out)
        elif isinstance(r, list):
            _walk(r, out)


def thread_from_archive(pid: str):
    post = arctic("posts/ids", {"ids": pid})
    tree = arctic("comments/tree", {"link_id": f"t3_{pid}", "limit": 9999})
    if not post or tree is None:
        return None, None
    comments: list[dict] = []
    _walk(tree, comments)
    return post[0], comments


def thread_from_browser(page, path: str):
    page.goto("https://www.reddit.com" + path, wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    post = page.eval_on_selector("shreddit-post", POST_JS)
    for _ in range(25):
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(700)
        buttons = page.locator("faceplate-partial[loading=action] button")
        if not buttons.count():
            break
        for i in range(min(buttons.count(), 8)):
            try:
                buttons.nth(i).click(timeout=2000)
                page.wait_for_timeout(600)
            except Exception:
                pass
    return post, page.eval_on_selector_all("shreddit-comment", COMMENTS_JS)


def write_thread(w: Writer, path: str, page=None, prefer_browser=False) -> int | None:
    """Write a thread's post and comments; return how many comments, or None if it could not be read."""
    pid = post_id(path)
    if not pid:
        log(f"  not a Reddit thread URL: {path}")
        return None
    path = path.split("?")[0].rstrip("/") + "/"
    url = "https://www.reddit.com" + path
    post = comments = None
    if not prefer_browser and pid:
        post, comments = thread_from_archive(pid)
    if post and comments is not None and (comments or not page):
        w.write(
            Record(
                "reddit",
                "post",
                url,
                text=(post.get("title", "") + "\n\n" + (post.get("selftext") or "")).strip(),
                id=f"t3_{pid}",
                thread_url=url,
                thread_title=post.get("title"),
                author=post.get("author"),
                created=iso(post.get("created_utc")),
                score=post.get("score"),
                replies=post.get("num_comments"),
                community=post.get("subreddit"),
                via="arctic-shift",
            )
        )
        n = 0
        for c in comments:
            if c.get("body") in GONE or c.get("body") is None:
                continue
            n += 1
            w.write(
                Record(
                    "reddit",
                    "comment",
                    url + c["id"] + "/",
                    text=c["body"],
                    id=f"t1_{c['id']}",
                    parent_id=c.get("parent_id"),
                    thread_url=url,
                    thread_title=post.get("title"),
                    author=c.get("author"),
                    created=iso(c.get("created_utc")),
                    score=c.get("score"),
                    community=post.get("subreddit"),
                    via="arctic-shift",
                )
            )
        return n
    if page is None:
        return None
    post, comments = thread_from_browser(page, path)
    if not post or not post.get("title"):
        log(f"  no thread at {url} (removed, private or blocked)")
        return None
    post["body"] = post.get("body") or ""
    sub = (post.get("sub") or "").removeprefix("r/")
    w.write(
        Record(
            "reddit",
            "post",
            url,
            text=(post["title"] + "\n\n" + post["body"]).strip(),
            id=f"t3_{pid}",
            thread_url=url,
            thread_title=post["title"],
            author=post.get("author"),
            created=iso(post.get("created")),
            score=_int(post.get("score")),
            replies=_int(post.get("comments")),
            community=sub,
            via="browser",
        )
    )
    n = 0
    for c in comments:
        if not c["text"]:
            continue
        n += 1
        w.write(
            Record(
                "reddit",
                "comment",
                url + (c["id"] or "").removeprefix("t1_") + "/",
                text=c["text"],
                id=c["id"],
                parent_id=c["parent"] or f"t3_{pid}",
                thread_url=url,
                thread_title=post["title"],
                author=c["author"],
                created=iso(c["created"]),
                score=_int(c["score"]),
                community=sub,
                via="browser",
            )
        )
    return n


def collect(w: Writer, term: str, sub: str | None = None, threads: int = 10) -> None:
    """Search Reddit for `term` and write every thread found with its comments."""
    with browser("en-US") as page:
        warm(page, sub)
        paths = search_threads(page, term, sub, threads)
        log(f"reddit: '{term}'{' in r/' + sub if sub else ''}: {len(paths)} threads")
        for p in paths:
            try:
                n = write_thread(w, p, page)
            except Exception as exc:  # one broken thread must not end the run
                log(f"  skipped {p}: {exc}")
                continue
            log(f"  {n if n is not None else 'skipped':>4} comments  {p}")


def archive(
    w: Writer,
    sub: str,
    term: str | None,
    after: str | None,
    before: str | None,
    limit: int = 100,
    comments: bool = True,
    window_days: int = 30,
) -> None:
    """Posts of a subreddit in a period (optionally with `term` in the title), newest first, from the
    archive, walked in date windows so the busy server does not time out. Default period: last 365 days."""
    end = datetime.fromisoformat(before) if before else datetime.now(UTC).replace(tzinfo=None)
    start = datetime.fromisoformat(after) if after else end - timedelta(days=365)
    window_days = max(1, window_days)
    got, failed = 0, 0
    hi = end
    while hi > start and got < limit:
        lo = max(start, hi - timedelta(days=window_days))
        params = {"subreddit": sub, "limit": 100, "after": lo.strftime("%Y-%m-%d"), "before": hi.strftime("%Y-%m-%d")}
        if term:
            params["title"] = term
        posts = arctic("posts/search", params)
        if posts and len(posts) >= 100:
            log(f"  window {params['after']}..{params['before']} has 100+ posts; lower --window-days to get them all")
        if posts is None:
            failed += 1
            log(f"  window {params['after']}..{params['before']} failed, skipped")
        for p in sorted(posts or [], key=lambda p: -p.get("created_utc", 0)):
            path = f"/r/{p['subreddit']}/comments/{p['id']}/"
            n = write_thread(w, path) if comments and p.get("num_comments") else None
            if n is not None:
                log(f"  {n:4d} comments  {p.get('title', '')[:70]}")
            else:
                if comments and p.get("num_comments"):
                    log(f"  comments unavailable (archive busy), post only: {p.get('title', '')[:60]}")
                w.write(
                    Record(
                        "reddit",
                        "post",
                        "https://www.reddit.com" + path,
                        text=(p.get("title", "") + "\n\n" + (p.get("selftext") or "")).strip(),
                        id=f"t3_{p['id']}",
                        thread_title=p.get("title"),
                        author=p.get("author"),
                        created=iso(p.get("created_utc")),
                        score=p.get("score"),
                        replies=p.get("num_comments"),
                        community=sub,
                        via="arctic-shift",
                    )
                )
            got += 1
            if got >= limit:
                break
        hi = lo
    log(f"reddit archive r/{sub}: {got} posts" + (f", {failed} date windows failed (server busy)" if failed else ""))
