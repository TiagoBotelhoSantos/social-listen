"""YouTube without an API key or login: videos from search or a channel, each with description, numbers,
transcript (captions) and comments, all through yt-dlp.

Measured 07/12/2026 (yt-dlp 2026.12.06, residential connection, no cookies):
- `ytsearchN:` with --flat-playlist lists videos in ~1.5 s with title, short description,
  channel, duration and views. Likes, comment count, date and captions need one full extraction per video.
- One `--dump-single-json --write-comments` call per video returns the metadata, the comments and the caption
  URLs together (~3.5 s for 100 comments). Comments carry text, like_count, author, parent ("root" or the parent
  comment id), timestamp. --dump-single-json implies simulate, so caption files are not written; the caption URLs
  in the JSON (`subtitles`, `automatic_captions`, json3 format) are fetched directly instead.
- `ytsearchdateN:` no longer exists in this yt-dlp ("Unsupported url scheme"), and the results-page sort filter
  (sp=CAI%3D) did not reorder results, so search is relevance-ordered only; use collect_channel for "latest".
- Transcript: a manual track in the video's language first, else the automatic track of the spoken language
  (`<lang>-orig`; YouTube also lists machine translations into every language, which are not what was said).
  Without any track and with local whisper installed, transcribe.transcribe_url is the fallback.
- No sign-in wall during the measurements below. When YouTube does ask ("Sign in to confirm you're not a bot",
  usually after many requests from one IP or from a data-centre IP), the video is skipped with that message. The
  default stays cookie-free; `cookies_from_browser="firefox"` (CLI: --cookies-from-browser) is an optional pass-through
  and uses a browser profile the user already logged into, so it is never on by default.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.request

from . import transcribe
from .common import Record, Writer, iso, log

YT = "https://www.youtube.com"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
ID_RE = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})")
SIGN_IN = "confirm you"  # "Sign in to confirm you're not a bot"


class YtdlpError(RuntimeError):
    pass


def video_id(url: str) -> str | None:
    m = ID_RE.search(url)
    return m.group(1) if m else (url if re.fullmatch(r"[\w-]{11}", url) else None)


def ytdlp(args: list[str], cookies_from_browser: str | None = None, timeout: int = 240) -> str:
    """Run yt-dlp as a module (same interpreter as this tool), return stdout; raise YtdlpError with its message."""
    cmd = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--ignore-config"]
    if cookies_from_browser:
        cmd += ["--cookies-from-browser", cookies_from_browser]
    last = ""
    for attempt in range(3):
        try:
            r = subprocess.run(cmd + args, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise YtdlpError("yt-dlp timed out") from exc
        if r.returncode == 0 or r.stdout.strip():
            return r.stdout
        last = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"exit {r.returncode}"
        # sign-in wall and removed videos do not get better by retrying; rate limits and network blips do
        if SIGN_IN in last or "unavailable" in last or "Private" in last:
            break
        time.sleep(3 * (attempt + 1))
    if SIGN_IN in last:
        last += " (YouTube wants a signed-in browser; rerun with --cookies-from-browser <browser> or wait and retry later)"
    raise YtdlpError(last)


def search_urls(query: str, limit: int, shorts: bool = False, cookies_from_browser: str | None = None) -> list[str]:
    """Video URLs for a keyword, in YouTube's relevance order. shorts adds the #shorts hint, which YouTube honours
    as a Shorts search (the results measured were all under 62 s)."""
    term = f"{query} #shorts" if shorts else query
    return flat_urls(ytdlp(["--flat-playlist", "--dump-json", f"ytsearch{limit}:{term}"], cookies_from_browser))


def flat_urls(out: str) -> list[str]:
    urls: list[str] = []
    for line in out.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        vid = e.get("id") or ""
        if re.fullmatch(r"[\w-]{11}", vid) and f"{YT}/watch?v={vid}" not in urls:
            urls.append(f"{YT}/watch?v={vid}")
    return urls


def channel_urls(channel: str, limit: int, shorts: bool = False, cookies_from_browser: str | None = None) -> list[str]:
    """Latest videos of a channel given as @handle, a channel URL or a bare handle."""
    if channel.startswith("http"):
        base = channel.split("?")[0].rstrip("/")
        base = re.sub(r"/(videos|shorts|streams|featured)$", "", base)
    else:
        base = f"{YT}/{channel if channel.startswith('@') else '@' + channel}"
    out = ytdlp(
        ["--flat-playlist", "--dump-json", "--playlist-end", str(limit), f"{base}/{'shorts' if shorts else 'videos'}"],
        cookies_from_browser,
    )
    return flat_urls(out)


def parse_json3(raw: str) -> str:
    """YouTube's json3 caption format -> plain text (word-level events are joined, line breaks become spaces)."""
    parts: list[str] = []
    for ev in json.loads(raw).get("events", []):
        txt = "".join(s.get("utf8", "") for s in ev.get("segs") or [])
        txt = txt.replace("\n", " ").strip()
        if txt:
            parts.append(txt)
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def pick_track(info: dict) -> tuple[str, dict] | None:
    """Choose a caption track: manual in the video language, any manual, then the automatic track of the spoken
    language. Returns (kind, format-entry) where the entry is the json3 download, or None."""
    lang = (info.get("language") or "").lower()
    short = lang.split("-")[0]
    manual, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}

    def json3(formats: list[dict]) -> dict | None:
        return next((f for f in formats if f.get("ext") == "json3"), None)

    def match(tracks: dict, suffix: str = "") -> str | None:
        for code in tracks:
            c = code.lower()
            if suffix and not c.endswith(suffix):
                continue
            if short and c.split("-")[0] == short:
                return code
        return None

    code = match(manual) or next(iter(manual), None)
    if code and (f := json3(manual[code])):
        return "manual", f
    code = match(auto, "-orig") or next((c for c in auto if c.endswith("-orig")), None) or match(auto)
    if code and (f := json3(auto[code])):
        return "auto", f
    return None


def fetch_text(url: str) -> str:
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except OSError:
            time.sleep(2 * (attempt + 1))
    return ""


def transcript_for(info: dict, url: str, whisper: bool) -> tuple[str, str]:
    """(text, how). Captions first; local speech recognition only when there are none."""
    track = pick_track(info)
    if track:
        try:
            text = parse_json3(fetch_text(track[1]["url"]))
        except (ValueError, KeyError):
            text = ""
        if text:
            return text, f"yt-dlp+captions-{track[0]}"
    if whisper and transcribe.available():
        text = transcribe.transcribe_url(url)
        if text:
            return text, "yt-dlp+whisper"
    return "", "yt-dlp"


def comment_records(info: dict, url: str, title: str, community: str | None) -> list[Record]:
    vid = info["id"]
    recs = []
    for c in info.get("comments") or []:
        parent = c.get("parent")
        recs.append(
            Record(
                "youtube",
                "comment",
                f"{url}&lc={c['id']}",
                text=c.get("text") or "",
                id=c["id"],
                parent_id=vid if parent in (None, "root") else parent,
                thread_url=url,
                thread_title=title,
                author=(c.get("author") or "").lstrip("@") or None,
                created=iso(c.get("timestamp")),
                score=c.get("like_count"),
                community=community,
                via="yt-dlp",
                extra={"pinned": bool(c.get("is_pinned")), "by_channel_owner": bool(c.get("author_is_uploader"))},
            )
        )
    return recs


def is_short(info: dict) -> bool:
    """Shorts have no flag in the metadata: up to 60 s, or a longer clip (limit is 3 min) tagged #shorts."""
    d = info.get("duration") or 9999
    return d <= 60 or (d <= 180 and "#shorts" in f"{info.get('title')} {info.get('description')}".lower())


def video_record(info: dict, url: str, transcript: str, via: str, community: str | None) -> Record:
    title = info.get("title") or ""
    created = iso(info.get("timestamp")) or (
        f"{info['upload_date'][:4]}-{info['upload_date'][4:6]}-{info['upload_date'][6:]}" if info.get("upload_date") else None
    )
    return Record(
        "youtube",
        "video",
        url,
        text=info.get("description") or "",
        id=info["id"],
        thread_url=url,
        thread_title=title,
        author=(info.get("uploader_id") or info.get("channel") or "").lstrip("@") or None,
        created=created,
        score=info.get("like_count"),
        replies=info.get("comment_count"),
        views=info.get("view_count"),
        transcript=transcript,
        lang=info.get("language"),
        community=community,
        via=via,
        extra={
            "title": title,
            "channel": info.get("channel"),
            "duration": info.get("duration"),
            "is_short": is_short(info),
            "tags": (info.get("tags") or [])[:15],
            "followers": info.get("channel_follower_count"),
        },
    )


def comment_args(comments: int, replies: int) -> list[str]:
    """max_comments=total,top-level,replies-total,replies-per-thread. Sorted by top, so the cap keeps the best ones."""
    if comments <= 0:
        return []
    return [
        "--write-comments",
        "--extractor-args",
        f"youtube:max_comments={comments},all,{comments if replies else 0},{replies};comment_sort=top",
    ]


def write_video(
    w: Writer,
    url: str,
    comments: int,
    community: str | None = None,
    whisper: bool = True,
    replies: int = 3,
    cookies_from_browser: str | None = None,
) -> int:
    out = ytdlp(["--skip-download", "--dump-single-json", *comment_args(comments, replies), "--", url], cookies_from_browser)
    info = json.loads(out)
    text, via = transcript_for(info, url, whisper)
    w.write(video_record(info, url, text, via, community))
    recs = comment_records(info, url, info.get("title") or "", community)[: max(comments, 0)]
    for r in recs:
        w.write(r)
    log(f"  {len(recs):4d} comments · transcript {len(text.split()):5d} words · {(info.get('title') or '')[:60]}")
    return len(recs)


def _run(w: Writer, urls: list[str], comments: int, community: str | None, **opts) -> None:
    for i, u in enumerate(urls):
        try:
            write_video(w, u, comments, community, **opts)
        except Exception as exc:  # one bad video must not stop the run
            log(f"  skipped {u}: {exc}")
        if i < len(urls) - 1:
            time.sleep(1.0)


def collect(
    w: Writer,
    query: str,
    limit: int = 10,
    comments: int = 100,
    shorts: bool = False,
    whisper: bool = True,
    replies: int = 3,
    cookies_from_browser: str | None = None,
    **_,
) -> None:
    urls = search_urls(query, limit, shorts, cookies_from_browser)
    log(f"youtube: {query}{' (shorts)' if shorts else ''}: {len(urls)} videos")
    _run(w, urls, comments, query, whisper=whisper, replies=replies, cookies_from_browser=cookies_from_browser)


def collect_channel(
    w: Writer,
    channel: str,
    limit: int = 10,
    comments: int = 100,
    shorts: bool = False,
    whisper: bool = True,
    replies: int = 3,
    cookies_from_browser: str | None = None,
) -> None:
    urls = channel_urls(channel, limit, shorts, cookies_from_browser)
    log(f"youtube: channel {channel}: {len(urls)} videos")
    _run(w, urls, comments, channel, whisper=whisper, replies=replies, cookies_from_browser=cookies_from_browser)


def collect_urls(
    w: Writer,
    urls: list[str],
    comments: int = 100,
    whisper: bool = True,
    replies: int = 3,
    cookies_from_browser: str | None = None,
    **_,
) -> None:
    clean = [f"{YT}/watch?v={v}" for u in urls if (v := video_id(u))]
    _run(w, clean, comments, None, whisper=whisper, replies=replies, cookies_from_browser=cookies_from_browser)
