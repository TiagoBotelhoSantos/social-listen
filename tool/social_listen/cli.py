"""social-listen: what people say on Reddit, TikTok and Instagram, as one JSONL file.

Every record has the same fields on every platform (see common.Record). Usernames are pseudonymized (salted
hash) unless --keep-authors is given.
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
    folder = Path.cwd() / "social-listen-data"
    if not folder.exists():
        folder.mkdir(parents=True)
        # collected posts are personal data: keep them out of whatever git repository this runs in
        (folder / ".gitignore").write_text("*\n")
    return folder / f"{datetime.now():%Y-%m-%d-%H%M}-{slug(name)}.jsonl"


def positive(v: str) -> int:
    n = int(v)
    if n < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return n


def cmd_topic(a):
    w = Writer(out_path(a, a.term), a.keep_authors)
    platforms = set(a.platforms.split(","))
    try:
        steps = []
        if "reddit" in platforms:
            for sub in a.subreddits.split(",") if a.subreddits else [None]:
                steps.append((f"reddit {sub or ''}", lambda sub=sub: reddit.collect(w, a.term, sub, a.threads)))
        if "tiktok" in platforms:
            steps.append(("tiktok", lambda: tiktok.collect(w, a.term, False, a.videos, a.comments, not a.no_whisper, a.locale)))
            if a.tiktok_tag:
                steps.append(
                    (
                        "tiktok tag",
                        lambda: tiktok.collect(w, a.tiktok_tag, True, a.videos, a.comments, not a.no_whisper, a.locale),
                    )
                )
        if "instagram" in platforms and (a.instagram or a.instagram_tag):
            handles = a.instagram.split(",") if a.instagram else None
            steps.append(
                ("instagram", lambda: instagram.collect(w, handles, a.instagram_tag, a.posts, a.comments, not a.no_whisper))
            )
        for name, step in steps:
            try:  # one blocked platform must not stop the others
                step()
            except Exception as exc:
                log(f"{name.strip()}: failed, continuing with the next platform: {exc}")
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
                n = reddit.write_thread(w, path, page)
                log(f"  {n if n is not None else 'skipped':>4} comments  {path}")
    finally:
        w.close()
    print(w.summary())


def cmd_tiktok(a):
    w = Writer(out_path(a, "tiktok-" + (a.term or "videos")), a.keep_authors)
    try:
        if a.urls:
            tiktok.collect_urls(w, a.urls, a.comments, not a.no_whisper, a.locale)
        elif a.term:
            tiktok.collect(w, a.term, a.tag, a.videos, a.comments, not a.no_whisper, a.locale)
        else:
            raise SystemExit("tiktok: give a search term or --urls")
    finally:
        w.close()
    print(w.summary())


def cmd_instagram(a):
    if not (a.urls or a.handles or a.tag):
        raise SystemExit("instagram: give profiles, --tag or --urls")
    w = Writer(out_path(a, "instagram-" + (a.tag or ",".join(a.handles or []) or "posts")), a.keep_authors)
    try:
        if a.urls:
            with instagram.browser("en-US", profile=INSTAGRAM_PROFILE if instagram.logged_in() else None) as page:
                for u in a.urls:
                    try:
                        instagram.write_post(w, u, None, not a.no_whisper, page, a.comments)
                    except Exception as exc:
                        log(f"  skipped {u}: {exc}")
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
        p.add_argument("--keep-authors", action="store_true", help="keep usernames instead of a salted hash")
        return p

    p = common(sub.add_parser("topic", help="one topic across Reddit, TikTok and Instagram"))
    p.add_argument("term")
    p.add_argument("--platforms", default="reddit,tiktok,instagram")
    p.add_argument("--subreddits", help="comma list; default searches all of Reddit")
    p.add_argument("--threads", type=positive, default=10, help="Reddit threads per search")
    p.add_argument("--videos", type=positive, default=10, help="TikTok videos per search")
    p.add_argument("--tiktok-tag", help="also read this TikTok hashtag")
    p.add_argument("--instagram", help="comma list of Instagram profiles to read")
    p.add_argument("--instagram-tag", help="Instagram hashtag (needs instagram-login)")
    p.add_argument("--posts", type=positive, default=12, help="Instagram posts per profile or hashtag")
    p.add_argument("--comments", type=int, default=200, help="max comments per video or post")
    p.add_argument("--no-whisper", action="store_true", help="skip local speech-to-text")
    p.add_argument("--locale", default="en-US", help="TikTok browser language, e.g. pt-BR (default en-US)")
    p.set_defaults(fn=cmd_topic)

    p = common(sub.add_parser("reddit", help="Reddit search, every thread with its comments"))
    p.add_argument("term")
    p.add_argument("--sub")
    p.add_argument("--threads", type=positive, default=10)
    p.set_defaults(fn=cmd_reddit)

    p = common(sub.add_parser("reddit-archive", help="all posts of a subreddit in a period (Arctic Shift)"))
    p.add_argument("sub")
    p.add_argument("--term", help="keyword in the title")
    p.add_argument("--after", help="YYYY-MM-DD")
    p.add_argument("--before", help="YYYY-MM-DD")
    p.add_argument("--limit", type=positive, default=100)
    p.add_argument("--no-comments", action="store_true")
    p.add_argument(
        "--window-days", type=positive, default=30, help="date window per archive query (lower it when the archive is busy)"
    )
    p.set_defaults(fn=cmd_reddit_archive)

    p = common(sub.add_parser("reddit-thread", help="specific Reddit threads by URL"))
    p.add_argument("urls", nargs="+")
    p.set_defaults(fn=cmd_reddit_thread)

    p = common(sub.add_parser("tiktok", help="TikTok search or hashtag, or specific video URLs"))
    p.add_argument("term", nargs="?")
    p.add_argument("--tag", action="store_true", help="treat term as a hashtag")
    p.add_argument("--urls", nargs="+")
    p.add_argument("--videos", type=positive, default=10)
    p.add_argument("--comments", type=int, default=200)
    p.add_argument("--no-whisper", action="store_true")
    p.add_argument("--locale", default="en-US", help="browser language, e.g. pt-BR (default en-US)")
    p.set_defaults(fn=cmd_tiktok)

    p = common(sub.add_parser("instagram", help="Instagram profiles, a hashtag (logged in) or post URLs"))
    p.add_argument("handles", nargs="*")
    p.add_argument("--tag")
    p.add_argument("--urls", nargs="+")
    p.add_argument("--posts", type=positive, default=12)
    p.add_argument("--comments", type=int, default=0, help="max comments per post (needs instagram-login)")
    p.add_argument("--no-whisper", action="store_true")
    p.set_defaults(fn=cmd_instagram)

    sub.add_parser("instagram-login", help="one-time manual login, secondary account").set_defaults(
        fn=lambda a: instagram.login()
    )

    p = sub.add_parser("read", help="any page as markdown through the stealth browser")
    p.add_argument("url")
    p.add_argument("--locale", default="en-US")
    p.set_defaults(fn=cmd_read)

    sub.add_parser("doctor", help="check what is installed").set_defaults(fn=cmd_doctor)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
