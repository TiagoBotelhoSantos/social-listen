"""social-listen: what people say on Reddit, TikTok and Instagram, as one JSONL file.

Every record has the same fields on every platform (see common.Record). Authors are replaced by a
short hash unless --keep-authors is given.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import __version__, instagram, reddit, tiktok, transcribe
from .common import INSTAGRAM_PROFILE, Writer, log, slug


def out_path(args, name: str) -> Path:
    if args.out:
        return Path(args.out).expanduser()
    return Path.cwd() / "social-listen-data" / f"{datetime.now():%Y-%m-%d-%H%M}-{slug(name)}.jsonl"


def cmd_topic(a):
    w = Writer(out_path(a, a.term), a.keep_authors)
    platforms = set(a.platforms.split(","))
    try:
        if "reddit" in platforms:
            for sub in (a.subreddits.split(",") if a.subreddits else [None]):
                reddit.collect(w, a.term, sub, a.threads)
        if "tiktok" in platforms:
            tiktok.collect(w, a.term, tag=False, videos=a.videos, comments=a.comments, whisper=not a.no_whisper)
            if a.tiktok_tag:
                tiktok.collect(w, a.tiktok_tag, tag=True, videos=a.videos, comments=a.comments, whisper=not a.no_whisper)
        if "instagram" in platforms and (a.instagram or a.instagram_tag):
            instagram.collect(w, a.instagram.split(",") if a.instagram else None, a.instagram_tag, a.posts,
                              a.comments if instagram.logged_in() else 0, not a.no_whisper)
    finally:
        w.close()
    print(w.summary())


def cmd_reddit(a):
    w = Writer(out_path(a, "reddit-" + a.term), a.keep_authors)
    try:
        reddit.collect(w, a.term, a.sub, a.threads)
    finally:
        w.close()
    print(w.summary())


def cmd_reddit_archive(a):
    w = Writer(out_path(a, f"reddit-{a.sub}-{a.term or 'all'}"), a.keep_authors)
    try:
        reddit.archive(w, a.sub, a.term, a.after, a.before, a.limit, not a.no_comments, a.window_days)
    finally:
        w.close()
    print(w.summary())


def cmd_reddit_thread(a):
    w = Writer(out_path(a, "reddit-thread"), a.keep_authors)
    try:
        with reddit.browser("en-US") as page:
            reddit.warm(page)
            for u in a.urls:
                path = "/" + u.split("reddit.com/", 1)[-1].split("?")[0].lstrip("/")
                log(f"  {reddit.write_thread(w, path, page):4d} comments  {path}")
    finally:
        w.close()
    print(w.summary())


def cmd_tiktok(a):
    w = Writer(out_path(a, "tiktok-" + (a.term or "videos")), a.keep_authors)
    try:
        if a.urls:
            tiktok.collect_urls(w, a.urls, a.comments, not a.no_whisper)
        else:
            tiktok.collect(w, a.term, a.tag, a.videos, a.comments, not a.no_whisper)
    finally:
        w.close()
    print(w.summary())


def cmd_instagram(a):
    w = Writer(out_path(a, "instagram-" + (a.tag or ",".join(a.handles or []) or "posts")), a.keep_authors)
    try:
        if a.urls:
            with instagram.browser("en-US", profile=INSTAGRAM_PROFILE if instagram.logged_in() else None) as page:
                for u in a.urls:
                    instagram.write_post(w, u, None, not a.no_whisper, page, a.comments)
        else:
            instagram.collect(w, a.handles, a.tag, a.posts, a.comments, not a.no_whisper)
    finally:
        w.close()
    print(w.summary())


def cmd_read(a):
    from .read import read
    text, ok = read(a.url, a.locale)
    print(text)
    if not ok:
        log("looks blocked or empty: the site may need a login or a different network")
        sys.exit(3)


def cmd_doctor(_a):
    checks = {
        "camoufox browser": subprocess.run([sys.executable, "-m", "camoufox", "path"], capture_output=True).returncode == 0,
        "yt-dlp": subprocess.run([sys.executable, "-m", "yt_dlp", "--version"], capture_output=True).returncode == 0,
        "ffmpeg (transcripts)": bool(shutil.which("ffmpeg")),
        "whisper.cpp (transcripts)": bool(transcribe.whisper_bin()),
        "whisper model (transcripts)": bool(transcribe.model_path()),
        "instagram login (comments, hashtags)": instagram.logged_in(),
    }
    for k, v in checks.items():
        print(f"{'ok ' if v else '-- '} {k}")
    if transcribe.model_path():
        print(f"    model: {transcribe.model_path()}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="social-listen", description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--out", help="JSONL file to append to (default: ./social-listen-data/<date>-<name>.jsonl)")
        p.add_argument("--keep-authors", action="store_true", help="keep usernames instead of a hash")
        return p

    p = common(sub.add_parser("topic", help="one topic across Reddit, TikTok and Instagram"))
    p.add_argument("term")
    p.add_argument("--platforms", default="reddit,tiktok,instagram")
    p.add_argument("--subreddits", help="comma list; default searches all of Reddit")
    p.add_argument("--threads", type=int, default=10, help="Reddit threads per search")
    p.add_argument("--videos", type=int, default=10, help="TikTok videos per search")
    p.add_argument("--tiktok-tag", help="also read this TikTok hashtag")
    p.add_argument("--instagram", help="comma list of Instagram profiles to read")
    p.add_argument("--instagram-tag", help="Instagram hashtag (needs instagram-login)")
    p.add_argument("--posts", type=int, default=12, help="Instagram posts per profile or hashtag")
    p.add_argument("--comments", type=int, default=200, help="max comments per video or post")
    p.add_argument("--no-whisper", action="store_true", help="skip local speech-to-text")
    p.set_defaults(fn=cmd_topic)

    p = common(sub.add_parser("reddit", help="Reddit search, every thread with its comments"))
    p.add_argument("term")
    p.add_argument("--sub")
    p.add_argument("--threads", type=int, default=10)
    p.set_defaults(fn=cmd_reddit)

    p = common(sub.add_parser("reddit-archive", help="all posts of a subreddit in a period (Arctic Shift)"))
    p.add_argument("sub")
    p.add_argument("--term", help="keyword in the title")
    p.add_argument("--after", help="YYYY-MM-DD")
    p.add_argument("--before", help="YYYY-MM-DD")
    p.add_argument("--limit", type=int, default=100)
    p.add_argument("--no-comments", action="store_true")
    p.add_argument("--window-days", type=int, default=30, help="date window per archive query")
    p.set_defaults(fn=cmd_reddit_archive)

    p = common(sub.add_parser("reddit-thread", help="specific Reddit threads by URL"))
    p.add_argument("urls", nargs="+")
    p.set_defaults(fn=cmd_reddit_thread)

    p = common(sub.add_parser("tiktok", help="TikTok search or hashtag, or specific video URLs"))
    p.add_argument("term", nargs="?")
    p.add_argument("--tag", action="store_true", help="treat term as a hashtag")
    p.add_argument("--urls", nargs="+")
    p.add_argument("--videos", type=int, default=10)
    p.add_argument("--comments", type=int, default=200)
    p.add_argument("--no-whisper", action="store_true")
    p.set_defaults(fn=cmd_tiktok)

    p = common(sub.add_parser("instagram", help="Instagram profiles, a hashtag (logged in) or post URLs"))
    p.add_argument("handles", nargs="*")
    p.add_argument("--tag")
    p.add_argument("--urls", nargs="+")
    p.add_argument("--posts", type=int, default=12)
    p.add_argument("--comments", type=int, default=0, help="max comments per post (needs instagram-login)")
    p.add_argument("--no-whisper", action="store_true")
    p.set_defaults(fn=cmd_instagram)

    sub.add_parser("instagram-login", help="one-time manual login, secondary account").set_defaults(
        fn=lambda a: instagram.login())

    p = sub.add_parser("read", help="any page as markdown through the stealth browser")
    p.add_argument("url")
    p.add_argument("--locale", default="en-US")
    p.set_defaults(fn=cmd_read)

    sub.add_parser("doctor", help="check what is installed").set_defaults(fn=cmd_doctor)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
