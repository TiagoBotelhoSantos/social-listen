"""Lemmy: public API search, posts and comment trees on any instance. No account, no key.

Measured 07/12/2026 (Brazilian residential IP):
- /api/v3/search?q=&type_=Posts answers logged out (200) on lemmy.world, lemmy.ml, sh.itjust.works, lemmy.ca,
  feddit.uk, feddit.org, beehaw.org, programming.dev, lemmy.eco.br, lemmy.pt. lemm.ee redirects (301) to another host.
- Pages are 50 posts, `page=N` works. "menopause": 50 on lemmy.world, 50 on lemmy.ml; "menopausa": 39 on
  lemmy.eco.br, 34 on lemmy.pt. Federated posts appear on several instances, so ap_id is what is deduplicated on.
- /api/v3/comment/list?post_id= returns the comment tree flat, 50 per page, with `path` ("0.parent.child") and
  counts (score, upvotes, child_count). Post counts: comments, score, upvotes, downvotes.
- Rate limit: lemmy.eco.br answers HTTP 400 {"error":"rate_limit_error"} after ~30 quick calls (not 429), so
  the client treats that as "wait and retry". Live: "menopause" limit=60 -> 60 posts + 938 comments (lemmy.world
  and lemmy.ml); "menopausa" on lemmy.eco.br + lemmy.pt limit=40 -> 39 + 1 posts, 140 comments (cap 30 per post).
- Lemmy reports language as a numeric language_id, kept in extra (no ISO code in the payload).
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .common import Record, Writer, iso, log

UA = f"social-listen/{__version__} (research tool)"
INSTANCES = ["lemmy.world", "lemmy.ml", "sh.itjust.works", "lemmy.ca", "lemmy.eco.br", "lemmy.pt"]
POST_URL = re.compile(r"https?://([^/]+)/post/(\d+)")
PAGE_PAUSE = 0.8
MAX_PAGES = 40


def api(instance: str, path: str, params: dict, tries: int = 4):
    url = f"https://{instance}/api/v3/{path}?{urllib.parse.urlencode(params)}"
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            # Lemmy reports its per-IP rate limit as HTTP 400 {"error":"rate_limit_error"} (lemmy.eco.br does, measured)
            limited = exc.code == 400 and b"rate_limit" in exc.read(300)
            if not limited and exc.code not in (429, 500, 502, 503, 504):
                log(f"  lemmy {instance}/{path}: HTTP {exc.code}")
                return None
            time.sleep(min(int(exc.headers.get("Retry-After") or 0) or 8 * (i + 1), 60))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            log(f"  lemmy {instance}/{path}: {exc} (try {i + 1}/{tries})")
            time.sleep(2 * (i + 1))
    return None


def shape_post(pv: dict, instance: str) -> Record:
    p, c, cm = pv["post"], pv.get("counts") or {}, pv.get("community") or {}
    text = "\n\n".join(x for x in (p.get("body"), p.get("url") and f"Link: {p['url']}") if x)
    extra = {
        "downvotes": c.get("downvotes"),
        "upvotes": c.get("upvotes"),
        "language_id": p.get("language_id"),
        "instance": instance,
        "nsfw": p.get("nsfw") or None,
        "link": p.get("url"),
    }
    return Record(
        "lemmy",
        "post",
        p.get("ap_id"),
        text=text,
        id=p.get("ap_id"),
        thread_title=p.get("name"),
        author=(pv.get("creator") or {}).get("name"),
        created=iso(p.get("published")),
        score=c.get("score"),
        replies=c.get("comments"),
        community=cm.get("name") and f"{cm['name']}@{urllib.parse.urlparse(cm.get('actor_id', '')).netloc or instance}",
        via="public-api",
        extra={k: v for k, v in extra.items() if v is not None},
    )


def shape_comment(cv: dict, post: dict, instance: str) -> Record:
    cm, c = cv["comment"], cv.get("counts") or {}
    path = (cm.get("path") or "").split(".")
    parent = path[-2] if len(path) > 2 else None  # path is "0.<ancestors>.<self>"; "0" means top level
    return Record(
        "lemmy",
        "comment",
        cm.get("ap_id"),
        text=cm.get("content") or "",
        id=cm.get("ap_id"),
        parent_id=parent,
        thread_url=post["post"].get("ap_id"),
        thread_title=post["post"].get("name"),
        author=(cv.get("creator") or {}).get("name"),
        created=iso(cm.get("published")),
        score=c.get("score"),
        replies=c.get("child_count"),
        community=(post.get("community") or {}).get("name"),
        via="public-api",
        extra={"language_id": cm.get("language_id"), "instance": instance, "local_id": cm.get("id")},
    )


def write_comments(w: Writer, instance: str, post: dict, cap: int) -> int:
    if cap <= 0 or not (post.get("counts") or {}).get("comments"):
        return 0
    n = 0
    for page in range(1, MAX_PAGES + 1):
        data = api(
            instance,
            "comment/list",
            {"post_id": post["post"]["id"], "limit": 50, "page": page, "sort": "Top", "max_depth": 8, "type_": "All"},
        )
        items = (data or {}).get("comments") or []
        for cv in items:
            if cv["comment"].get("deleted") or cv["comment"].get("removed"):
                continue
            w.write(shape_comment(cv, post, instance))
            n += 1
            if n >= cap:
                return n
        if len(items) < 50:
            break
        time.sleep(PAGE_PAUSE)
    return n


def write_post(w: Writer, instance: str, pv: dict, comments: int) -> None:
    p = pv["post"]
    if p.get("deleted") or p.get("removed"):
        return
    w.write(shape_post(pv, instance))
    n = write_comments(w, instance, pv, comments)
    log(f"  {p.get('ap_id')}  score {pv['counts']['score']}  comments {pv['counts']['comments']}  read {n}")


def collect(
    w: Writer, query: str, limit: int = 10, comments: int = 100, instances: list[str] | None = None, sort: str = "TopAll"
) -> None:
    """Search posts on each instance (sort TopAll|New|Old|Active...), deduplicated across instances by ap_id,
    up to `limit` posts in total, with their comment trees."""
    seen: set[str] = set()
    log(f"lemmy: searching '{query}' on {len(instances or INSTANCES)} instances (up to {limit} posts)")
    for inst in instances or INSTANCES:
        n = 0
        for page in range(1, MAX_PAGES + 1):
            if len(seen) >= limit:
                return
            data = api(inst, "search", {"q": query, "type_": "Posts", "sort": sort, "limit": 50, "page": page})
            posts = (data or {}).get("posts") or []
            for pv in posts:
                ap = pv["post"].get("ap_id")
                if ap in seen:
                    continue
                seen.add(ap)
                try:
                    write_post(w, inst, pv, comments)
                    n += 1
                except Exception as exc:
                    log(f"  skipped {ap}: {exc}")
                if len(seen) >= limit:
                    break
            if len(posts) < 50:
                break
            time.sleep(PAGE_PAUSE)
        log(f"lemmy: {inst}: {n} new posts")


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    """Read specific posts: https://<instance>/post/<id>."""
    for url in urls:
        m = POST_URL.match(url)
        if not m:
            log(f"  skipped {url}: not a Lemmy post URL")
            continue
        inst, pid = m.groups()
        try:
            data = api(inst, "post", {"id": pid})
            if not data:
                raise RuntimeError("post not readable")
            write_post(w, inst, data["post_view"], comments)
        except Exception as exc:
            log(f"  skipped {url}: {exc}")
