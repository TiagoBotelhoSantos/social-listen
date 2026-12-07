"""social-listen: what people say across social networks, forums, reviews, news and the web, as one JSONL file.

Every record has the same fields on every platform (see common.Record). Usernames are pseudonymized (salted
hash) unless --keep-authors is given.
"""

from __future__ import annotations

import argparse
import importlib
import inspect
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


def day(v: str) -> str:
    try:
        return datetime.strptime(v, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError("use YYYY-MM-DD, e.g. 2026-11-01") from None


def writer(a, name: str, query: str | None) -> Writer:
    """The output file for this command, with the options every collecting command shares."""
    options = {k: v for k, v in vars(a).items() if k not in ("fn", "argv") and isinstance(v, (str, int, float, bool, list))}
    path = out_path(a, name)
    try:  # fail now, not after an hour of collecting
        path.parent.mkdir(parents=True, exist_ok=True)
        path.open("a", encoding="utf-8").close()
    except OSError as exc:
        raise SystemExit(f"social-listen: cannot write {path}: {exc.strerror or exc}") from None
    a.writer = Writer(
        path,
        a.keep_authors,
        query or "",
        query=query,
        after=getattr(a, "after", None) if a.cmd != "reddit-archive" else None,
        before=getattr(a, "before", None) if a.cmd != "reddit-archive" else None,
        exclude=a.exclude.split(",") if getattr(a, "exclude", None) else None,
        drop_authors=a.drop_authors,
        command=["social-listen", *getattr(a, "argv", [])],
        options=options,
    )
    return a.writer


def positive(v: str) -> int:
    n = int(v)
    if n < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return n


def count(v: str) -> int:
    n = int(v)
    if n < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return n


# Sources with the same shape: collect(w, query, limit, comments, **options), collect_urls(w, urls, comments) and,
# where it exists, a per-account reader. name -> (module, help, account function, what the account is)
SOURCES = {
    "youtube": ("youtube", "YouTube search: videos, transcripts and comments", "collect_channel", "channel"),
    "x": ("x", "X (Twitter): posts and replies", "collect_user", "profile"),
    "threads": ("threads", "Threads: posts and replies", "collect_user", "profile"),
    "facebook": ("facebook", "Facebook public Pages: posts and comments", "collect_page", "page"),
    "bluesky": ("bluesky", "Bluesky: posts and replies", "collect_user", "profile"),
    "mastodon": ("mastodon", "Mastodon hashtags: posts and replies", None, None),
    "lemmy": ("lemmy", "Lemmy: posts and comments", None, None),
    "telegram": ("telegram", "Telegram public channels: posts and comments", "collect_channel", "channel"),
    "kwai": ("kwai", "Kwai: videos and their spoken text", "collect_user", "profile"),
    "hackernews": ("hackernews", "Hacker News: stories and comment trees", None, None),
    "stackexchange": ("stackexchange", "Stack Exchange: questions, answers and comments", None, None),
    "forums": ("forums", "any forum (Discourse, phpBB, XenForo, vBulletin...): threads and replies", None, None),
    "web": ("web", "web search: pages and blog posts with their comments", "crawl_site", "site"),
    "news": ("news", "Google News and Bing News: articles", None, None),
    "feeds": ("feeds", "RSS, Atom, podcasts and blogs by URL (podcasts are transcribed)", None, None),
    "reviews": ("reviews", "Google Play and App Store reviews of an app", "collect_trustpilot", "trustpilot domain"),
    "reclameaqui": ("reclameaqui", "Reclame Aqui: complaints about a company and its replies", None, None),
}
SORT_HELP = {
    "bluesky": "top (default) or latest",
    "lemmy": "TopAll (default), New, Old, Active, Hot, TopYear, TopMonth...",
    "stackexchange": "relevance (default), votes, creation or activity",
    "reviews": "newest (default) or relevant (Google Play; the App Store is always newest)",
    "reclameaqui": "LATEST (default), ANSWERED, EVALUATED or SOLVED",
}
# What `topic` reads when --platforms is not given: everything that takes a free-text topic.
TOPIC_DEFAULT = (
    "reddit,tiktok,youtube,x,instagram,threads,facebook,bluesky,mastodon,lemmy,telegram,kwai,hackernews,forums,web,news"
)
LANG_FROM_LOCALE = {"pt": "pt", "en": "en", "es": "es", "fr": "fr", "de": "de", "it": "it"}


def _call(fn, *args, **options):
    """Call fn with only the options it accepts, so one CLI can drive collectors with different knobs."""
    params = inspect.signature(fn).parameters
    if not any(p.kind is p.VAR_KEYWORD for p in params.values()):
        options = {k: v for k, v in options.items() if k in params}
    return fn(*args, **{k: v for k, v in options.items() if v is not None})


SINCE = {"d": "day", "w": "week", "m": "month", "y": "year"}


def _options(a) -> dict:
    # --lang wins; otherwise a non-default --locale (pt-BR) implies the language. The default locale implies
    # nothing, so a run without flags does not filter out posts in other languages.
    lang = getattr(a, "lang", None)
    locale = getattr(a, "locale", None)
    if not lang and locale and locale != "en-US":
        lang = LANG_FROM_LOCALE.get(locale.split("-")[0].lower())
    lang = lang.split("-")[0].lower() if lang else None
    since = getattr(a, "since", None)
    after = getattr(a, "after", None)
    if not since and after and getattr(a, "cmd", None) != "reddit-archive":
        # search engines filter by the last day, week, month or year: the smallest that still reaches --after
        days = (datetime.now().date() - datetime.strptime(after, "%Y-%m-%d").date()).days
        since = next((k for k, n in (("d", 1), ("w", 7), ("m", 31), ("y", 366)) if days <= n), None)
    opts = {
        "lang": lang,
        "since": SINCE.get(since, since),
        "site": getattr(a, "site", None),
        "sort": getattr(a, "sort", None),
        "country": getattr(a, "country", None),
        "cookies_from_browser": getattr(a, "cookies_from_browser", None),
        "whisper": False if getattr(a, "no_whisper", False) else None,
        "shorts": True if getattr(a, "shorts", False) else None,
        "voices": False if getattr(a, "all_pages", False) else None,
    }
    for name in ("instances", "forums", "sites", "channels"):
        v = getattr(a, name, None)
        opts[name] = v.split(",") if v else None
    if getattr(a, "cmd", None) == "reclameaqui":  # its order is called status: LATEST, ANSWERED, EVALUATED, SOLVED
        opts["status"] = opts.pop("sort")
    if opts["whisper"] is False:
        opts["transcribe_audio"] = False  # the feeds module's name for it
    return opts


def cmd_source(a):
    module, _help, account_fn, _what = SOURCES[a.cmd]
    mod = importlib.import_module(f".{module}", __package__)
    a.account = getattr(a, "account", None)
    name = a.cmd + "-" + (a.term or a.account or "urls")
    if not (a.urls or a.account or a.term):
        raise SystemExit(f"{a.cmd}: give a search term, --urls or --account")
    if a.account and not account_fn:
        raise SystemExit(f"{a.cmd}: --account is not supported")
    w = writer(a, name, a.term or a.account or None)
    opts = _options(a)
    error = None
    try:
        if a.urls:
            _call(mod.collect_urls, w, a.urls, a.comments, limit=a.limit, **opts)
        elif a.account:
            _call(getattr(mod, account_fn), w, a.account, a.limit, a.comments, **opts)
        else:
            _call(mod.collect, w, a.term, a.limit, a.comments, **opts)
    except Exception as exc:  # keep what was written and say why it stopped
        error = exc
        log(f"{a.cmd}: stopped: {type(exc).__name__}: {exc}")
    finally:
        w.source_done(a.cmd, 0, error)
        w.close()
    print(w.summary())


def cmd_login(a):
    mod = {"instagram": instagram}.get(a.site) or importlib.import_module(f".{a.site}", __package__)
    mod.login()


def cmd_topic(a):
    platforms = set((TOPIC_DEFAULT if a.platforms == "all" else a.platforms).split(","))
    unknown = platforms - set(SOURCES) - {"reddit", "tiktok", "instagram"}
    if unknown:
        raise SystemExit(f"topic: unknown platforms {', '.join(sorted(unknown))}")
    w = writer(a, a.term, a.term)
    opts = _options(a)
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
        if "instagram" in platforms:
            handles = a.instagram.split(",") if a.instagram else None
            steps.append(
                (
                    "instagram",
                    lambda: instagram.collect(w, handles, a.instagram_tag, a.posts, a.comments, not a.no_whisper, query=a.term),
                )
            )
        for name in SOURCES:
            if name in platforms:
                mod = importlib.import_module(f".{SOURCES[name][0]}", __package__)
                steps.append((name, lambda mod=mod: _call(mod.collect, w, a.term, a.limit, a.comments, **opts)))
        for name, step in steps:
            before, dup_before, error = w.total(), w.duplicates, None
            try:  # one blocked platform must not stop the others
                step()
            except Exception as exc:
                error = exc
                log(f"{name.strip()}: failed, continuing with the next platform: {exc}")
            w.source_done(name.strip(), before, error, dup_before)
    finally:
        w.close()
    print(w.summary())


def cmd_reddit(a):
    w = writer(a, "reddit-" + a.term, a.term)
    try:
        reddit.collect(w, a.term, a.sub, a.threads)
    finally:
        w.close()
    print(w.summary())


def cmd_reddit_archive(a):
    w = writer(a, f"reddit-{a.sub}-{a.term or 'all'}", a.term or f"r/{a.sub}")
    try:
        reddit.archive(w, a.sub, a.term, a.after, a.before, a.limit, not a.no_comments, a.window_days)
    finally:
        w.close()
    print(w.summary())


def cmd_reddit_thread(a):
    w = writer(a, "reddit-thread", None)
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
    w = writer(a, "tiktok-" + (a.term or "videos"), a.term)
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
    if not (a.urls or a.handles or a.tag or a.search):
        raise SystemExit("instagram: give profiles, --search, --tag or --urls")
    what = a.search or a.tag or ",".join(a.handles or []) or None
    w = writer(a, "instagram-" + (what or "posts"), what)
    try:
        if a.urls:
            with instagram.browser("en-US", profile=INSTAGRAM_PROFILE if instagram.logged_in() else None) as page:
                for u in a.urls:
                    try:
                        instagram.write_post(w, u, None, not a.no_whisper, page, a.comments)
                    except Exception as exc:
                        log(f"  skipped {u}: {exc}")
        else:
            instagram.collect(w, a.handles, a.tag, a.posts, a.comments, not a.no_whisper, query=a.search)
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


CSV_COLUMNS = [
    "platform",
    "type",
    "created",
    "community",
    "author",
    "text",
    "transcript",
    "thread_title",
    "score",
    "replies",
    "views",
    "lang",
    "query",
    "url",
    "thread_url",
    "id",
    "parent_id",
    "via",
    "run",
    "collected_at",
    "extra",
]
CELL_MAX = 32000  # spreadsheets refuse cells over 32,767 characters (long transcripts)


def export_csv(src: Path, dest: Path) -> int:
    """One row per record, the same columns for every source, `extra` as JSON. UTF-8 with a BOM, so Excel reads
    accents right on a double click."""
    import csv
    import json

    n = 0
    with src.open(encoding="utf-8") as fin, dest.open("w", encoding="utf-8-sig", newline="") as fout:
        out = csv.DictWriter(fout, CSV_COLUMNS, extrasaction="ignore")
        out.writeheader()
        for line in fin:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            r["extra"] = json.dumps(r.get("extra") or {}, ensure_ascii=False)
            for k in ("text", "transcript", "extra"):
                if isinstance(r.get(k), str) and len(r[k]) > CELL_MAX:
                    r[k] = r[k][:CELL_MAX] + " [cut: see the JSONL]"
            out.writerow(r)
            n += 1
    return n


def cmd_export(a):
    for f in a.files:
        src = Path(f).expanduser()
        dest = src.with_suffix(".csv")
        print(f"{export_csv(src, dest)} rows -> {dest}")


def cmd_doctor(_a):
    checks = {
        "camoufox browser": subprocess.run([sys.executable, "-m", "camoufox", "path"], capture_output=True).returncode == 0,
        "yt-dlp": subprocess.run([sys.executable, "-m", "yt_dlp", "--version"], capture_output=True).returncode == 0,
        "ffmpeg (transcripts)": bool(shutil.which("ffmpeg")),
        "whisper.cpp (transcripts)": bool(transcribe.whisper_bin()),
        "whisper model (transcripts)": bool(transcribe.model_path()),
        "instagram login (optional: hashtag pages, replies)": instagram.logged_in(),
        "x login (optional: all replies, X's own search)": importlib.import_module(".x", __package__).LOGGED_IN_MARK.exists(),
    }
    for k, v in checks.items():
        print(f"{'ok ' if v else '-- '} {k}")
    if transcribe.model_path():
        print(f"    model: {transcribe.model_path()}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="social-listen", description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, dates: bool = True):
        p.add_argument("--out", help="JSONL file to append to (default: ./social-listen-data/<date>-<name>.jsonl)")
        p.add_argument("--keep-authors", action="store_true", help="keep usernames instead of a salted hash")
        p.add_argument("--drop-authors", action="store_true", help="no author at all, not even the pseudonym")
        p.add_argument(
            "--exclude", help="comma list of words: items whose text or thread title has one are left out, with their thread"
        )
        if dates:
            p.add_argument("--after", type=day, help="only items dated on or after YYYY-MM-DD (comments by their own date)")
            p.add_argument("--before", type=day, help="only items dated on or before YYYY-MM-DD")
        return p

    p = common(sub.add_parser("topic", help="one topic across every source at once"))
    p.add_argument("term")
    p.add_argument(
        "--platforms",
        default="all",
        help=f"comma list (default all: {TOPIC_DEFAULT}); also reviews, reclameaqui, stackexchange",
    )
    p.add_argument("--limit", type=positive, default=10, help="posts, videos or articles per source (other sources)")
    p.add_argument("--lang", help="language code for search and news, e.g. pt (default from --locale)")
    p.add_argument("--subreddits", help="comma list; default searches all of Reddit")
    p.add_argument("--threads", type=positive, default=10, help="Reddit threads per search")
    p.add_argument("--videos", type=positive, default=10, help="TikTok videos per search")
    p.add_argument("--tiktok-tag", help="also read this TikTok hashtag")
    p.add_argument("--instagram", help="comma list of Instagram profiles to read")
    p.add_argument("--instagram-tag", help="Instagram hashtag (logged out: found through web search)")
    p.add_argument("--posts", type=positive, default=12, help="Instagram posts per profile or hashtag")
    p.add_argument("--comments", type=count, default=200, help="max comments per video or post")
    p.add_argument("--no-whisper", action="store_true", help="skip local speech-to-text")
    p.add_argument("--locale", default="en-US", help="TikTok browser language, e.g. pt-BR (default en-US)")
    p.set_defaults(fn=cmd_topic)

    p = sub.add_parser("export", help="a JSONL file as CSV for spreadsheets (same name, .csv)")
    p.add_argument("files", nargs="+")
    p.set_defaults(fn=cmd_export)

    p = common(sub.add_parser("reddit", help="Reddit search, every thread with its comments"))
    p.add_argument("term")
    p.add_argument("--sub", help="only this subreddit")
    p.add_argument("--threads", "--limit", type=positive, default=10, help="threads to read")
    p.set_defaults(fn=cmd_reddit)

    p = common(sub.add_parser("reddit-archive", help="all posts of a subreddit in a period (Arctic Shift)"), dates=False)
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
    p.add_argument("--videos", "--limit", type=positive, default=10, help="videos to read")
    p.add_argument("--comments", type=count, default=200, help="max comments per video")
    p.add_argument("--no-whisper", action="store_true")
    p.add_argument("--locale", default="en-US", help="browser language, e.g. pt-BR (default en-US)")
    p.set_defaults(fn=cmd_tiktok)

    p = common(sub.add_parser("instagram", help="Instagram profiles, a keyword, a hashtag or post URLs"))
    p.add_argument("handles", nargs="*")
    p.add_argument("--search", help="keyword: posts found through web search, no login")
    p.add_argument("--tag")
    p.add_argument("--urls", nargs="+")
    p.add_argument("--posts", "--limit", type=positive, default=12, help="posts per profile, hashtag or search")
    p.add_argument("--comments", type=count, default=100, help="max comments per post (top-level without a login)")
    p.add_argument("--no-whisper", action="store_true")
    p.set_defaults(fn=cmd_instagram)

    sub.add_parser("instagram-login", help="optional one-time manual login (hashtag pages, replies)").set_defaults(
        fn=lambda a: instagram.login()
    )

    for name, (_module, help_text, account_fn, account_what) in SOURCES.items():
        p = common(sub.add_parser(name, help=help_text))
        p.add_argument("term", nargs="?", help="what to search for" if name != "feeds" else "feed or site URLs, space-separated")
        p.add_argument("--urls", nargs="+", help="specific post, video, thread or article URLs")
        if account_fn:
            p.add_argument("--account", help=f"read one {account_what} instead of searching")
        p.add_argument("--limit", type=positive, default=10, help="posts, videos, threads or articles")
        p.add_argument("--comments", type=count, default=100, help="max comments or replies per item")
        p.add_argument("--lang", help="language code, e.g. pt or en")
        if name in ("web", "news"):
            p.add_argument("--since", choices=["d", "w", "m", "y"], help="only results from the last day, week, month or year")
        if name == "web":
            p.add_argument("--site", help="only this domain")
            p.add_argument(
                "--all-pages", action="store_true", help="keep every result, not only people's own accounts and discussions"
            )
        if name in ("bluesky", "lemmy", "stackexchange", "reviews", "reclameaqui"):
            p.add_argument("--sort", help=SORT_HELP[name])
        if name in ("mastodon", "lemmy"):
            p.add_argument("--instances", help="comma list of instance hosts")
        if name == "forums":
            p.add_argument("--forums", help="comma list of forum base URLs to search")
        if name == "stackexchange":
            p.add_argument("--sites", help="comma list of Stack Exchange sites")
        if name == "telegram":
            p.add_argument("--channels", help="comma list of channels to read instead of discovering them")
        if name == "reviews":
            p.add_argument("--country", help="store country, e.g. br or us")
        if name in ("youtube", "kwai", "feeds"):
            p.add_argument("--no-whisper", action="store_true", help="skip local speech-to-text")
        if name == "youtube":
            p.add_argument("--shorts", action="store_true", help="only Shorts")
            p.add_argument("--cookies-from-browser", help="optional: pass a browser name to yt-dlp if YouTube asks to sign in")
        p.set_defaults(fn=cmd_source)

    p = sub.add_parser("login", help="optional one-time manual login in a visible window (x, instagram)")
    p.add_argument("site", choices=["x", "instagram"])
    p.set_defaults(fn=cmd_login)

    p = sub.add_parser("read", help="any page as markdown through the stealth browser")
    p.add_argument("url")
    p.add_argument("--locale", default="en-US")
    p.set_defaults(fn=cmd_read)

    sub.add_parser("doctor", help="check what is installed").set_defaults(fn=cmd_doctor)

    a = ap.parse_args(argv)
    a.argv = list(sys.argv[1:] if argv is None else argv)
    a.fn(a)
    w = getattr(a, "writer", None)
    if w is not None and not w.total() and not w.duplicates:
        log("nothing was collected: see the lines above for why (blocked, no results, or a wrong term or URL)")
        sys.exit(1)


if __name__ == "__main__":
    main()
