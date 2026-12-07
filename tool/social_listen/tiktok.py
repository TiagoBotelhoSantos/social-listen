"""TikTok without login: videos from search or hashtag, each with caption, numbers, transcript and comments.

Measured 07/12/2026:
- /search?q= and /tag/<tag> list videos logged out (12 and ~57 per page); /search/video needs login.
- The video page's rehydration JSON carries caption, stats and subtitle (transcript) links.
- Clicking the comment icon fails (a consent modal covers it), but fetch('/api/comment/list/')
  from inside the page is signed by TikTok's own script: 20 top-level comments per call, cursor
  paging, 321 comments read from one video.
- When TikTok has no subtitle track, the transcript falls back to local Whisper.
"""

from __future__ import annotations

import json
import urllib.parse

from . import transcribe
from .common import Record, Writer, browser, iso, log

COMMENTS_JS = """async ([id, cursor]) => {
  const q = new URLSearchParams({aid: '1988', aweme_id: id, count: '20', cursor: String(cursor)});
  const r = await fetch(`/api/comment/list/?${q}`, {credentials: 'include'});
  if (!r.ok) return {status: r.status};
  const j = await r.json();
  return {status: r.status, has_more: j.has_more, cursor: j.cursor, total: j.total,
          comments: (j.comments || []).map(c => ({cid: c.cid, text: c.text, likes: c.digg_count, author: (c.user||{}).unique_id,
                     replies: c.reply_comment_total, created: c.create_time, lang: c.comment_language}))};
}"""

FETCH_TEXT_JS = "async u => { const r = await fetch(u); return r.ok ? await r.text() : ''; }"


def vtt_to_text(vtt: str) -> str:
    lines = [l.strip() for l in vtt.splitlines()]
    keep = [l for l in lines if l and l != "WEBVTT" and "-->" not in l and not l.isdigit()]
    return " ".join(dict.fromkeys(keep))


def list_videos(page, term: str, tag: bool, limit: int) -> list[str]:
    url = (
        f"https://www.tiktok.com/tag/{urllib.parse.quote(term.lstrip('#'))}"
        if tag
        else f"https://www.tiktok.com/search?q={urllib.parse.quote(term)}"
    )
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(7000)
    vids: list[str] = []
    for _ in range(max(3, limit // 6)):
        for v in page.eval_on_selector_all("a[href*='/video/']", "els => els.map(e => e.href.split('?')[0])"):
            if v not in vids:
                vids.append(v)
        if len(vids) >= limit:
            break
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(1800)
    return vids[:limit]


def write_video(w: Writer, page, url: str, max_comments: int, community: str | None, whisper: bool) -> int:
    url = url.split("?")[0].rstrip("/")
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    raw = page.eval_on_selector("#__UNIVERSAL_DATA_FOR_REHYDRATION__", "e => e.textContent")
    item = json.loads(raw)["__DEFAULT_SCOPE__"].get("webapp.video-detail", {}).get("itemInfo", {}).get("itemStruct", {})
    if not item:
        log(f"  no video data at {url} (removed or private)")
        return 0
    subs = item.get("video", {}).get("subtitleInfos", [])
    lang = item.get("textLanguage") or ""
    sub = next((s for s in subs if lang and s.get("LanguageCodeName", "").startswith(lang[:2])), subs[0] if subs else None)
    transcript, via = "", "browser"
    if sub:
        transcript = vtt_to_text(page.evaluate(FETCH_TEXT_JS, sub["Url"]))
    if not transcript and whisper and transcribe.available():
        transcript, via = transcribe.transcribe_url(url), "browser+whisper"
    stats = item.get("stats", {})
    vid = url.rsplit("/", 1)[1]
    w.write(
        Record(
            "tiktok",
            "video",
            url,
            text=item.get("desc", ""),
            id=vid,
            thread_url=url,
            thread_title=item.get("desc", "")[:120],
            author=item.get("author", {}).get("uniqueId"),
            created=iso(item.get("createTime")),
            score=stats.get("diggCount"),
            replies=stats.get("commentCount"),
            views=stats.get("playCount"),
            transcript=transcript,
            community=community,
            via=via,
            extra={
                "shares": stats.get("shareCount"),
                "saves": stats.get("collectCount"),
                "duration": item.get("video", {}).get("duration"),
            },
        )
    )
    n, cursor, seen = 0, 0, set()
    while n < max_comments:
        r = page.evaluate(COMMENTS_JS, [vid, cursor])
        if r.get("status") != 200 or not r.get("comments"):
            break
        for c in r["comments"]:
            if c["cid"] in seen or n >= max_comments:
                continue
            seen.add(c["cid"])
            n += 1
            w.write(
                Record(
                    "tiktok",
                    "comment",
                    f"{url}?comment={c['cid']}",
                    text=c["text"],
                    id=c["cid"],
                    parent_id=vid,
                    thread_url=url,
                    thread_title=item.get("desc", "")[:120],
                    author=c.get("author"),
                    created=iso(c.get("created")),
                    score=c.get("likes"),
                    replies=c.get("replies"),
                    lang=c.get("lang"),
                    community=community,
                    via="browser",
                )
            )
        if not r.get("has_more") or r.get("cursor") in (None, cursor):
            break
        cursor = r["cursor"]
        page.wait_for_timeout(900)
    log(f"  {n:4d} comments · transcript {len(transcript.split()):4d} words · {item.get('desc', '')[:60]}")
    return n


def collect(
    w: Writer, term: str, tag: bool = False, videos: int = 10, comments: int = 200, whisper: bool = True, locale: str = "en-US"
) -> None:
    with browser(locale) as page:
        urls = list_videos(page, term, tag, videos)
        log(f"tiktok: {'#' if tag else ''}{term}: {len(urls)} videos")
        for u in urls:
            try:
                write_video(w, page, u, comments, ("#" if tag else "") + term, whisper)
            except Exception as exc:
                log(f"  skipped {u}: {exc}")


def collect_urls(w: Writer, urls: list[str], comments: int = 200, whisper: bool = True, locale: str = "en-US") -> None:
    with browser(locale) as page:
        for u in urls:
            try:
                write_video(w, page, u.split("?")[0], comments, None, whisper)
            except Exception as exc:
                log(f"  skipped {u}: {exc}")
