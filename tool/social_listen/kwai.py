"""Kwai (kwai.com, big in Brazil) without login: videos from keyword search, each with caption, numbers and the
transcript Kwai publishes on the video page. Comments are NOT readable logged out.

Measured 07/12/2026:
- Search: the site's own endpoint POST /rest/o/w/pwa/v2/search/word/outer answers plain HTTP (no cookies, no browser):
  `{"searchWord": "menopausa", "pcursor": <offset>, "count": <=50, "url": ".../discover/menopausa", ...}` returns
  `feeds` with caption, like_count, view_count, comment_count, forward_count, timestamp, author (kwai_id, user_name).
  pcursor is an offset: 12 pages of 50 gave 600 rows, but offset paging is unstable (duplicates grow from 0 to ~45%
  per page), so rows are de-duplicated by photo id. ~70% of the rows mention the keyword, the rest are loosely related
  health content. count=100 is refused (result 11). The page UI has the search box disabled when logged out; the API
  behind /discover/<term> still works, which is what this module calls. Without the `url` field the API answers
  result 11 ("check your connection").
- Video page https://www.kwai.com/@<kwai_id>/video/<photo_id> (plain GET): the meta og:description holds a transcript
  text (Kwai's own speech/on-screen text recognition, uppercase and sometimes duplicated phrases); the rehydration
  object window.__NUXT__ holds the full video record. No yt-dlp extractor exists for Kwai (not in --list-extractors),
  but the mp4 contentUrl is a direct file, so local whisper can read it when there is no page transcript.
- Comments: POST /rest/o/w/pc/getComments/list answers {"result":1} with NO rootComments, with or without cookies, for
  videos whose counters say 794, 4,594 and 1,851 comments; the real page shows an empty list too. Sub-comments
  (getSubComments/list) need a root comment id, so they are unreachable too. Comments need a logged-in session.
- User page https://www.kwai.com/@<kwai_id>: first ~11 videos and the profile counters in window.__NUXT__ (browser).
- Hashtag page https://www.kwai.com/topic/<tag>: ~23 videos in window.__NUXT__; the search API above covers the same.
- robots.txt only disallows Chinese/Russian crawlers and Bytespider; sitemap lists no videos.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import transcribe
from .common import Record, Writer, browser, iso, log

BASE = "https://www.kwai.com"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
PAGE = 50  # largest count the API accepts
MAX_PAGES = 30
VIDEO_URL_RE = re.compile(r"kwai\.com/@([^/?#]+)/video/(\d+)")
OG_DESC_RE = re.compile(r'<meta[^>]+property="og:description"[^>]+content="([^"]*)"')
COMMENTS_NOTE = "  kwai: comments are not served to logged-out visitors (getComments/list returns none); videos only"


def request(url: str, body: dict | None = None, referer: str = BASE + "/", tries: int = 3) -> str:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": UA, "Referer": referer, "Accept-Language": "pt-BR,pt;q=0.9"}
    if data:
        headers["Content-Type"] = "application/json"
    last: Exception | None = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code not in (429, 500, 502, 503, 504):
                break
        except OSError as exc:
            last = exc
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def search_page(term: str, offset: int, count: int = PAGE) -> list[dict]:
    """One page of search rows. The `url` field must be the discover URL of the term or the API refuses (result 11)."""
    slug = urllib.parse.quote(term.strip().replace(" ", "-"))
    body = {
        "ai_content": False,
        "need_ld_json": False,
        "need_tdk": False,
        "searchWord": term,
        "pcursor": offset,
        "mobile": True,
        "request_source": 1102,
        "fromUser": False,
        "seoDefaultFilterV2": True,
        "url": f"{BASE}/discover/{slug}",
        "count": count,
    }
    d = json.loads(request(f"{BASE}/rest/o/w/pwa/v2/search/word/outer", body, referer=f"{BASE}/discover/{slug}"))
    if d.get("result") != 1:
        raise RuntimeError(f"search refused: {d.get('error_msg') or d}")
    return d.get("feeds") or []


def search(term: str, limit: int) -> list[dict]:
    """Up to `limit` distinct rows. Offset paging repeats rows, so stop after pages with nothing new."""
    rows: dict[str, dict] = {}
    stale = 0
    for page in range(MAX_PAGES):
        got = search_page(term, page * PAGE, min(PAGE, max(limit, 10)))
        fresh = [r for r in got if str(r.get("photo_id_str") or r.get("photo_id")) not in rows]
        for r in fresh:
            rows[str(r.get("photo_id_str") or r.get("photo_id"))] = r
        stale = stale + 1 if not fresh else 0
        if len(rows) >= limit or not got or stale >= 2:
            break
        time.sleep(0.6)
    return list(rows.values())[:limit]


def video_url(row: dict) -> str:
    return f"{BASE}/@{row.get('kwai_id') or 'user'}/video/{row.get('photo_id_str') or row.get('photo_id')}"


def clean(text: str | None) -> str:
    return html.unescape(text or "").strip()


def page_transcript(html_text: str, caption: str = "") -> str:
    """The og:description of a video page is the transcript; when Kwai has none it is empty or repeats the caption."""
    m = OG_DESC_RE.search(html_text)
    text = clean(m.group(1)) if m else ""
    return "" if text == caption else text


def fetch_transcript(url: str, caption: str) -> str:
    try:
        return page_transcript(request(url), caption)
    except RuntimeError:
        return ""


def video_record(row: dict, transcript: str, via: str, community: str | None) -> Record:
    caption = clean(row.get("caption"))
    ext = row.get("ext_params") or {}
    return Record(
        "kwai",
        "video",
        video_url(row),
        text=caption,
        id=str(row.get("photo_id_str") or row.get("photo_id")),
        thread_url=video_url(row),
        thread_title=caption[:120],
        author=row.get("kwai_id"),
        created=iso(int(row["timestamp"]) // 1000) if row.get("timestamp") else None,
        score=row.get("like_count"),
        replies=row.get("comment_count"),
        views=row.get("view_count"),
        transcript=transcript,
        community=community,
        via=via,
        extra={
            "shares": row.get("forward_count"),
            "duration_ms": ext.get("video"),
            "ai_generated": row.get("ai_generated") or row.get("is_ai_generated"),
            "comments_readable": False,
        },
    )


def mp4_of(row: dict) -> str | None:
    urls = row.get("main_mv_urls") or []
    return urls[0].get("url") if urls else None


def write_row(w: Writer, row: dict, community: str | None, whisper: bool, transcript: str | None = None) -> None:
    caption = clean(row.get("caption"))
    via = "guest-api+page"
    if transcript is None:
        transcript = fetch_transcript(video_url(row), caption)
    if not transcript and whisper and transcribe.available() and mp4_of(row):
        transcript, via = transcribe.transcribe_url(mp4_of(row)), "guest-api+whisper"
    w.write(video_record(row, transcript or "", via, community))
    log(
        f"  {row.get('like_count', 0):>7} likes · {row.get('comment_count', 0):>5} comments (unreadable) · "
        f"transcript {len((transcript or '').split()):4d} words · {caption[:50]}"
    )


def collect(w: Writer, query: str, limit: int = 10, comments: int = 100, whisper: bool = True, **_) -> None:
    """Search videos by keyword. `comments` is accepted for symmetry but Kwai serves none logged out."""
    rows = search(query, limit)
    log(f"kwai: {query}: {len(rows)} videos")
    if comments:
        log(COMMENTS_NOTE)
    for i, row in enumerate(rows):
        try:
            write_row(w, row, query, whisper)
        except Exception as exc:  # one bad video must not stop the run
            log(f"  skipped {video_url(row)}: {exc}")
        if i < len(rows) - 1:
            time.sleep(0.5)


# window.__NUXT__ is the result of an inline function, not JSON. Camoufox evaluates in an isolated world where the
# page's own window.__NUXT__ is invisible, so the inline script's text is run again here.
NUXT_JS = """() => {
  const t = [...document.scripts].map(s => s.textContent).find(s => s.trim().startsWith('window.__NUXT__='));
  if (!t) return {};
  const w = {}; new Function('window', t)(w); return JSON.parse(JSON.stringify(w.__NUXT__));
}"""


def nuxt_state(page) -> dict:
    return page.evaluate(NUXT_JS) or {}


def pick_video(state: dict, photo_id: str) -> tuple[dict | None, str]:
    """The video of a /@user/video/<id> page (the first photoList item, which is the page's own video), and the
    transcript from its VideoObject ld+json."""
    data = (state.get("data") or [{}])[0]
    rows = data.get("photoList") or []
    row = next((r for r in rows if str(r.get("photo_id_str")) == photo_id), rows[0] if rows else None)
    transcript = ""
    for seo in data.get("seoData") or []:
        inner = seo.get("innerHTML") if isinstance(seo, dict) else None
        if isinstance(inner, dict) and inner.get("transcript"):
            transcript = clean(inner["transcript"])
    return row, transcript


def collect_urls(w: Writer, urls: list[str], comments: int = 100, whisper: bool = True, **_) -> None:
    targets = [(m.group(1), m.group(2), u) for u in urls if (m := VIDEO_URL_RE.search(u))]
    for u in urls:
        if not VIDEO_URL_RE.search(u):
            log(f"  skipped {u}: not a kwai.com/@user/video/<id> URL")
    if not targets:
        return
    if comments:
        log(COMMENTS_NOTE)
    with browser("pt-BR") as page:
        for _user, pid, u in targets:
            try:
                page.goto(f"{BASE}/@{_user}/video/{pid}", wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(1500)
                row, transcript = pick_video(nuxt_state(page), pid)
                if not row:
                    raise RuntimeError("no video data (removed or private)")
                write_row(w, row, None, whisper, transcript=transcript)
            except Exception as exc:
                log(f"  skipped {u}: {exc}")


def collect_user(w: Writer, handle: str, limit: int = 10, comments: int = 100, whisper: bool = True) -> None:
    """The latest videos of a profile (the page ships the first ~11; more would need the logged-in feed)."""
    handle = handle.lstrip("@")
    with browser("pt-BR") as page:
        page.goto(f"{BASE}/@{handle}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1500)
        data = (nuxt_state(page).get("data") or [{}])[0]
        rows = ((data.get("feedsData") or {}).get("feeds") or [])[:limit]
    log(f"kwai: @{handle}: {len(rows)} videos")
    if comments:
        log(COMMENTS_NOTE)
    for row in rows:
        row.setdefault("kwai_id", handle)
        try:
            write_row(w, row, f"@{handle}", whisper)
        except Exception as exc:
            log(f"  skipped {video_url(row)}: {exc}")
