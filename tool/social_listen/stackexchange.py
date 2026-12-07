"""Stack Exchange network (Stack Overflow and ~180 other Q&A sites) through the public API 2.3, no key.

Measured 07/12/2026 (Brazilian residential IP):
- /search/advanced?q=&site=<site>&filter=withbody works with no key; the quota is 300 requests per day per IP
  (`quota_max` in every response, logged after each run). A site costs 3 requests: search, answers for every
  question in one call (ids joined by ';'), comments for every question and answer in one call.
- Responses are always gzip, even when the client does not ask; the module decodes them itself.
- Site parameters are the API names: stackoverflow, pt.stackoverflow, health, parenting, workplace, money,
  interpersonal, medicalsciences, ... (list at /sites). A wrong name answers HTTP 400.
- The API may send `backoff` (seconds); the module sleeps that long before the next call.
"""

from __future__ import annotations

import gzip
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import urlparse

from . import __version__
from .common import Record, Writer, iso, log
from .forums import html_text

API = "https://api.stackexchange.com/2.3"
UA = f"social-listen/{__version__} (research tool)"
LIFESTYLE_SITES = ["parenting", "health", "workplace", "money", "interpersonal", "lifehacks"]
state = {"quota": None}


def api(path: str, params: dict, tries: int = 3):
    """GET one endpoint; returns the parsed JSON or None. Honors `backoff`, retries 429/5xx."""
    url = f"{API}/{path}?{urllib.parse.urlencode({'filter': 'withbody', **params})}"
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
            data = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
            state["quota"] = data.get("quota_remaining")
            if data.get("backoff"):
                time.sleep(min(int(data["backoff"]), 60))
            return data
        except urllib.error.HTTPError as exc:
            body = exc.read()
            try:
                body = gzip.decompress(body)
            except OSError:
                pass
            log(f"  stackexchange {path}: HTTP {exc.code} {body[:120].decode(errors='replace')}")
            if exc.code not in (429, 500, 502, 503, 504):
                return None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            log(f"  stackexchange {path}: {exc}")
        time.sleep(2 * (i + 1))
    return None


def batches(ids: list[int], n: int = 100):
    for i in range(0, len(ids), n):
        yield ";".join(str(x) for x in ids[i : i + n])


def fetch_all(path_fmt: str, ids: list[int], site: str, extra: dict | None = None) -> list[dict]:
    """Items for a list of ids, 100 ids per request, following has_more up to 5 pages."""
    out: list[dict] = []
    for chunk in batches(ids):
        for page in range(1, 6):
            d = api(path_fmt.format(chunk), {"site": site, "pagesize": 100, "page": page, **(extra or {})})
            if not d:
                break
            out += d.get("items", [])
            if not d.get("has_more"):
                break
    return out


def question_record(q: dict, site: str, n_comments: int) -> Record:
    return Record(
        "stackexchange",
        "post",
        q["link"],
        text=(q.get("title", "") + "\n\n" + html_text(q.get("body", ""), False)).strip(),
        id=f"{site}:q{q['question_id']}",
        thread_url=q["link"],
        thread_title=q.get("title"),
        author=(q.get("owner") or {}).get("display_name"),
        created=iso(q.get("creation_date")),
        score=q.get("score"),
        replies=q.get("answer_count"),
        views=q.get("view_count"),
        community=site,
        via="public-api",
        extra={"tags": q.get("tags", []), "is_answered": q.get("is_answered"), "comments": n_comments},
    )


def answer_record(a: dict, q: dict, site: str) -> Record:
    return Record(
        "stackexchange",
        "comment",
        f"{q['link']}#{a['answer_id']}",
        text=html_text(a.get("body", ""), False),
        id=f"{site}:a{a['answer_id']}",
        parent_id=f"{site}:q{q['question_id']}",
        thread_url=q["link"],
        thread_title=q.get("title"),
        author=(a.get("owner") or {}).get("display_name"),
        created=iso(a.get("creation_date")),
        score=a.get("score"),
        community=site,
        via="public-api",
        extra={"kind": "answer", "accepted": bool(a.get("is_accepted"))},
    )


def comment_record(c: dict, parent: dict, q: dict, site: str) -> Record:
    return Record(
        "stackexchange",
        "comment",
        f"{q['link']}#comment{c['comment_id']}_{c['post_id']}",
        text=html_text(c.get("body", ""), False),
        id=f"{site}:c{c['comment_id']}",
        parent_id=parent,
        thread_url=q["link"],
        thread_title=q.get("title"),
        author=(c.get("owner") or {}).get("display_name"),
        created=iso(c.get("creation_date")),
        score=c.get("score"),
        community=site,
        via="public-api",
        extra={"kind": "comment"},
    )


def collect_site(w: Writer, query: str, site: str, limit: int, comments: int, sort: str = "relevance") -> int:
    d = api("search/advanced", {"q": query, "site": site, "pagesize": min(limit, 100), "order": "desc", "sort": sort})
    qs = (d or {}).get("items", [])[:limit]
    if not qs:
        log(f"  {site}: no questions")
        return 0
    return write_questions(w, qs, site, comments)


def write_questions(w: Writer, qs: list[dict], site: str, comments: int) -> int:
    by_q = {q["question_id"]: q for q in qs}
    answers = fetch_all("questions/{}/answers", list(by_q), site, {"order": "desc", "sort": "votes"})
    post_ids = list(by_q) + [a["answer_id"] for a in answers]
    cms = fetch_all("posts/{}/comments", post_ids, site, {"order": "asc", "sort": "creation"}) if comments else []
    by_post: dict[int, list[dict]] = {}
    for c in cms:
        by_post.setdefault(c["post_id"], []).append(c)
    written = 0
    for q in qs:
        qid = q["question_id"]
        mine = [a for a in answers if a["question_id"] == qid]
        w.write(question_record(q, site, len(by_post.get(qid, []))))
        thread = 0
        for a in mine:
            if thread >= comments:
                break
            w.write(answer_record(a, q, site))
            thread += 1
        for pid, parent in [(qid, f"{site}:q{qid}")] + [(a["answer_id"], f"{site}:a{a['answer_id']}") for a in mine]:
            for c in by_post.get(pid, []):
                if thread >= comments:
                    break
                w.write(comment_record(c, parent, q, site))
                thread += 1
        written += thread
        log(f"  {q['link']}: {len(mine)} answers, {thread} replies")
    return written


def collect(
    w: Writer, query: str, limit: int = 10, comments: int = 100, sites: list[str] | None = None, sort: str = "relevance", **_
) -> None:
    """`limit` questions per site, each with its answers and comments (up to `comments` replies per question)."""
    for site in sites or ["stackoverflow"]:
        try:
            collect_site(w, query, site, limit, comments, sort)
        except Exception as exc:
            log(f"  skipped site {site}: {exc}")
    log(f"  stackexchange quota remaining today: {state['quota']}")


def site_of(url: str) -> str | None:
    """API site name from a question URL: stackoverflow.com -> stackoverflow, health.stackexchange.com -> health,
    pt.stackoverflow.com -> pt.stackoverflow."""
    host = (urlparse(url).hostname or "").removeprefix("www.")
    if not host.endswith(".com"):
        return None
    return host.removesuffix(".com").removesuffix(".stackexchange")


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    """Question URLs (/questions/<id>/...), each with its answers and comments."""
    by_site: dict[str, list[int]] = {}
    for url in urls:
        m = re.search(r"/(?:questions|q)/(\d+)", url)
        site = site_of(url)
        if not m or not site:
            log(f"  skipped {url}: not a Stack Exchange question URL")
            continue
        by_site.setdefault(site, []).append(int(m.group(1)))
    for site, ids in by_site.items():
        try:
            qs = fetch_all("questions/{}", ids, site)
            write_questions(w, qs, site, comments)
        except Exception as exc:
            log(f"  skipped site {site}: {exc}")
