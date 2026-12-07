"""Mastodon and the fediverse: public hashtag timelines and reply contexts of big instances. No account.

Measured 07/12/2026 (Brazilian residential IP), tag "menopause" / "menopausa":
- /api/v1/timelines/tag/<tag> answers logged out on mastodon.social, mastodon.online, mas.to, mastodon.world,
  fosstodon.org, techhub.social, social.vivaldi.net, bolha.us, mastodon.com.br, mastodon.scot, mastodon.uno
  (200, up to 40 statuses per page, paging with max_id; 300 requests per 5 minutes per IP).
  Live run: collect("menopause", limit=150, comments=30) -> 150 posts + 71 replies, all from one instance's
  timeline (4 pages). collect("menopausa", lang="pt") -> 28 posts: the Brazilian instances' tags (bolha.us 7,
  mastodon.com.br 10 posts in total) are mostly the same federated posts, removed as duplicates.
- They answer 422 "This method requires an authenticated user" on ursal.zone, masto.donte.com.br, mstdn.social,
  infosec.exchange and chaos.social (instance admin turned public timelines off), and 410/000 on dead ones.
- /api/v2/search?type=statuses answers 200 with EMPTY lists on every instance logged out (full-text status
  search needs a login); type=hashtags does answer, but only returns tag names and usage history.
- /api/v1/statuses/<id>/context answers logged out: all descendants (replies tree), 9 for a status with 2 replies counted.
- A tag timeline of one instance includes federated posts from many others, so the same post shows up on
  several instances under different local ids; `uri` is the stable id and is what is deduplicated on.
"""

from __future__ import annotations

import html
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import __version__
from .common import Record, Writer, iso, log

UA = f"social-listen/{__version__} (research tool)"
INSTANCES = ["mastodon.social", "mastodon.online", "mas.to", "mastodon.world", "bolha.us", "mastodon.com.br"]
STATUS_URL = re.compile(r"https?://([^/]+)/(?:@[^/]+|users/[^/]+/statuses)/(\d+)")
PAGE_PAUSE = 0.5
MAX_PAGES = 40
MAX_TAGS = 3


def get_json(url: str, tries: int = 3):
    """GET JSON. 422/410/404 mean the instance closed that door (not worth retrying); 429/5xx back off."""
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                return None
            time.sleep(min(int(exc.headers.get("Retry-After") or 0) or 4 * (i + 1), 60))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            time.sleep(2 * (i + 1))
    return None


def to_text(content: str) -> str:
    """Status HTML -> plain text: <br> and paragraph ends become newlines, tags are dropped, entities decoded."""
    s = re.sub(r"<br\s*/?>", "\n", content or "")
    s = re.sub(r"</p>\s*<p[^>]*>", "\n\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def hashtags(query: str) -> list[str]:
    """Hashtags worth trying for a free-text query: the words, then all words glued (tags have no spaces
    or accents-as-separators). 'perimenopausa sintomas' -> perimenopausa, sintomas, perimenopausasintomas."""
    q = unicodedata.normalize("NFKD", query.lower())
    q = "".join(c for c in q if not unicodedata.combining(c))
    words = [x for x in re.split(r"[^a-z0-9]+", q.replace("#", " ")) if x]
    tags = list(dict.fromkeys(words))
    if len(words) > 1:
        tags.insert(0, "".join(words))
    return tags[:MAX_TAGS]


def shape(s: dict, kind: str = "post", thread_url: str | None = None, instance: str = "") -> Record:
    acct = s.get("account") or {}
    extra = {
        "reblogs": s.get("reblogs_count"),
        "quotes": s.get("quotes_count"),
        "instance": instance,
        "tags": [t["name"] for t in s.get("tags") or []],
        "sensitive": s.get("sensitive") or None,
        "spoiler": s.get("spoiler_text") or None,
    }
    return Record(
        "mastodon",
        kind,
        s.get("url") or s.get("uri"),
        text=to_text(s.get("content")),
        id=s.get("uri"),
        parent_id=s.get("in_reply_to_id") if kind == "comment" else None,
        thread_url=thread_url,
        author=acct.get("acct"),
        created=iso(s.get("created_at")),
        score=s.get("favourites_count"),
        replies=s.get("replies_count"),
        lang=s.get("language"),
        community=instance or None,
        via="public-api",
        extra={k: v for k, v in extra.items() if v not in (None, [], "")},
    )


def tag_pages(instance: str, tag: str, lang: str | None, max_pages: int = MAX_PAGES):
    """Yield statuses of a public hashtag timeline, newest first, following max_id."""
    max_id = None
    for _ in range(max_pages):
        q = {"limit": 40}
        if max_id:
            q["max_id"] = max_id
        data = get_json(f"https://{instance}/api/v1/timelines/tag/{urllib.parse.quote(tag)}?{urllib.parse.urlencode(q)}")
        if not data:
            return
        for s in data:
            if not lang or s.get("language") == lang:
                yield s
        max_id = data[-1]["id"]
        time.sleep(PAGE_PAUSE)


def write_replies(w: Writer, instance: str, status: dict, cap: int) -> int:
    if cap <= 0 or not status.get("replies_count"):
        return 0
    ctx = get_json(f"https://{instance}/api/v1/statuses/{status['id']}/context")
    if not ctx:
        return 0
    thread = status.get("url") or status.get("uri")
    by_id = {status["id"]: status.get("uri")}
    out = (ctx.get("descendants") or [])[:cap]
    for d in out:
        by_id[d["id"]] = d.get("uri")
    for d in out:
        rec = shape(d, "comment", thread_url=thread, instance=instance)
        rec.parent_id = by_id.get(d.get("in_reply_to_id")) or status.get("uri")
        w.write(rec)
    return len(out)


def collect(
    w: Writer,
    query: str,
    limit: int = 10,
    comments: int = 100,
    instances: list[str] | None = None,
    lang: str | None = None,
) -> None:
    """Read the public hashtag timelines derived from `query` on each instance, up to `limit` posts in total
    (deduplicated across instances), plus the replies of each. `lang` keeps one language code ("pt")."""
    tags = hashtags(query)
    seen: set[str] = set()
    log(f"mastodon: tags {tags} on {len(instances or INSTANCES)} instances (up to {limit} posts)")
    for inst in instances or INSTANCES:
        for tag in tags:
            if len(seen) >= limit:
                return
            n = 0
            for s in tag_pages(inst, tag, lang):
                uri = s.get("uri") or s.get("url")
                if s.get("reblog") or uri in seen:
                    continue
                seen.add(uri)
                try:
                    w.write(shape(s, instance=inst))
                    c = write_replies(w, inst, s, comments)
                    n += 1
                    log(f"  {s.get('url')}  likes {s.get('favourites_count', 0)}  replies {s.get('replies_count', 0)}  read {c}")
                except Exception as exc:
                    log(f"  skipped {s.get('url')}: {exc}")
                if len(seen) >= limit:
                    break
            log(f"mastodon: {inst} #{tag}: {n} new posts")


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    """Read specific statuses: https://<instance>/@user/<id> or /users/<user>/statuses/<id>."""
    for url in urls:
        m = STATUS_URL.match(url)
        if not m:
            log(f"  skipped {url}: not a Mastodon status URL")
            continue
        inst, sid = m.groups()
        try:
            s = get_json(f"https://{inst}/api/v1/statuses/{sid}")
            if not s:
                raise RuntimeError("status not readable logged out")
            w.write(shape(s, instance=inst))
            c = write_replies(w, inst, s, comments)
            log(f"  {url}  replies {s.get('replies_count', 0)}  read {c}")
        except Exception as exc:
            log(f"  skipped {url}: {exc}")
