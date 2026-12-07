"""X (Twitter) without an API key: posts and replies, search by keyword, one profile's recent posts.

Measured 07/12/2026 (all logged out unless said otherwise):
- Guest token: the web app's public bearer plus POST api.x.com/1.1/guest/activate.json works with plain urllib
  (no TLS fingerprinting needed). With it GraphQL answers UserByScreenName, UserTweets (20 posts per page, cursor
  paging, 3 pages in a row without trouble) and TweetResultByRestId. TweetDetail, UserTweetsAndReplies and
  SearchTimeline answer an empty HTTP 404 to a guest, with fresh ids from the live bundle. The old REST search
  (1.1/search/tweets.json, 2/search/adaptive.json) answers 404 "Sorry, that page does not exist".
- Query ids live in the legacy bundle, which x.com now serves only on /i/tweetdeck (the home page ships a new
  Relay app whose ids need other variables). discover_ops() reads them from there each run; the ids measured today
  are the fallback. An id that is gone answers 404; a missing variable answers 422 naming it, and gql() fills it.
- Replies: the server-rendered page x.com/i/status/<id> embeds the logged-out conversation (the TweetDetail answer
  as JSON): the post, its author's own thread and about 3 curated replies, whatever the real reply count (432
  replies on one NASA post gave 3). More replies sit behind "See all the replies" and a login wall.
  23 of 23 statuses read this way in 16 s, no throttling, with views, likes, reposts, quotes and bookmarks.
- fxtwitter: /<user>/status/<id> returns text, counts, views, lang, no replies (its /2/thread is the author's own
  thread); its search answers 503 "X/Twitter search is unavailable". Flaky: user lookups answered 404 for live
  accounts on and off. vxtwitter answers 403 (Cloudflare challenge). cdn.syndication.twimg.com/tweet-result answers
  200 with text, likes and only a reply count (conversation_count). Used here only as a fallback for the post.
- Mirrors: xcancel.com answers 451 "service is suspended"; nitter.net shows the takedown notice; the other
  instances do not resolve or sit behind a bot check (Cloudflare 403, "Making sure you're not a bot", 429).
- Keyword discovery without X search: DuckDuckGo's HTML results through Camoufox (a plain HTTP client gets the
  "select the ducks" challenge, HTTP 202; Bing returns unrelated pages for site: queries). `site:x.com menopause`
  gave 96 distinct statuses over 15 result pages, `site:x.com inurl:status menopause` 219, 252 together (~65 s
  per query). Search engines index old and popular posts first, not the latest ones.
- collect(w, "menopause", limit=20, comments=50): 20 statuses, 81 records (65 posts including the authors' own
  thread parts, 16 replies), ~2.5 min, no skips. collect_user("NASA", 5, 20): 5 posts, 3 replies each.
- Real search and full replies need an account: login() + collect(..., logged_in=True) open x.com/search?f=live
  in a persistent Camoufox profile and read the GraphQL answers the page itself requests. UNTESTED: nobody
  could log in while this was written.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

from .common import HOME, Record, Writer, browser, iso, log, private_dir

X_PROFILE = HOME / "x-profile"
LOGGED_IN_MARK = X_PROFILE / "logged-in"

# The public bearer the web app itself ships; with a guest token it reads public data.
BEARER = "AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
# Ids measured 07/12/2026, used only when the live bundle cannot be read.
FALLBACK_OPS = {
    "UserByScreenName": "AMIBMjtxEEATh4z8V9GtRg",
    "UserTweets": "D6z-FJI2pKuwEeYYxVIGbg",
    "TweetResultByRestId": "U8lc5aomF5krJzZ9vJ9wxg",
}
OP_RE = re.compile(r'queryId:"([^"]+)",operationName:"(\w+)"')
STATUS_RE = re.compile(r"(?:x|twitter)\.com(?:/|%2F)(\w+)(?:/|%2F)status(?:es)?(?:/|%2F)(\d+)")
ID_RE = re.compile(r"/status(?:es)?/(\d+)")
SKIP_KEYS = {"quoted_status_result", "retweeted_status_result"}
_ops: dict[str, str] = {}


# ---------- plain HTTP ----------


def fetch(url: str, headers: dict | None = None, data: bytes | None = None, tries: int = 3) -> tuple[int, str]:
    """(status, body). Retries 429 and 5xx with backoff; other HTTP errors come back as a status, not an exception."""
    head = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=head)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            return e.code, body
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))
    return 0, ""


def discover_ops() -> dict[str, str]:
    """GraphQL query ids from the web bundle X serves today (they change every few weeks)."""
    if _ops:
        return _ops
    _ops.update(FALLBACK_OPS)
    try:
        status, home = fetch("https://x.com/i/tweetdeck")
        for js in sorted(set(re.findall(r"https://abs\.twimg\.com/responsive-web/client-web/main\.[\w.]+\.js", home))):
            _, bundle = fetch(js)
            found = {name: qid for qid, name in OP_RE.findall(bundle)}
            if found:
                _ops.update(found)
                return _ops
        log("  x: query ids not found in the bundle, using the ones measured on 07/12/2026")
    except Exception as e:
        log(f"  x: could not read the bundle ({e}), using the ids measured on 07/12/2026")
    return _ops


class Guest:
    """A guest token for api.x.com GraphQL, renewed when X refuses it."""

    def __init__(self):
        self.token = ""

    def headers(self) -> dict:
        if not self.token:
            status, body = fetch("https://api.x.com/1.1/guest/activate.json", {"Authorization": f"Bearer {BEARER}"}, b"")
            if status != 200:
                raise RuntimeError(f"guest token HTTP {status}")
            self.token = json.loads(body)["guest_token"]
        return {"Authorization": f"Bearer {BEARER}", "x-guest-token": self.token}

    def gql(self, op: str, variables: dict) -> dict | None:
        """One GraphQL read. None when X answers 404 (the id is gone, or the operation is closed to guests).
        A 422 names a variable the query needs and we left out: it is filled with false and the call repeats."""
        qid = discover_ops().get(op)
        if not qid:
            return None
        variables = dict(variables)
        for _ in range(15):
            q = urllib.parse.urlencode({"variables": json.dumps(variables, separators=(",", ":"))})
            status, body = fetch(f"https://api.x.com/graphql/{qid}/{op}?{q}", self.headers())
            if status in (401, 403, 429) and self.token:
                self.token = ""  # expired or rate limited: a new guest token starts a new quota
                time.sleep(2)
                continue
            if status == 422:
                missing = re.findall(r'"message":"must be defined","path":\["variable","(\w+)"\]', body)
                if not missing:
                    raise RuntimeError(f"{op}: HTTP 422 {body[:120]}")
                variables.update({m: False for m in missing})
                continue
            if status == 404:
                return None
            if status != 200:
                raise RuntimeError(f"{op}: HTTP {status}")
            return json.loads(body)
        raise RuntimeError(f"{op}: gave up after repeated refusals")


# ---------- reading tweets out of X's JSON ----------


def js_unescape(s: str) -> str:
    """JavaScript string-literal escapes (the page embeds its JSON inside one) back to text."""
    simple = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}

    def one(m):
        g = m.group(1)
        return chr(int(g[1:], 16)) if g[0] in "xu" else simple.get(g, g)

    out = re.sub(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", one, s, flags=re.S)
    return out.encode("utf-16", "surrogatepass").decode("utf-16", "replace")  # joins 😀 pairs


def conversation_from_page(html: str) -> dict | None:
    """The logged-out conversation the server embedded in a status page, or None."""
    k = html.find('value:"{\\"data\\":{\\"threaded_conversation')
    if k < 0:
        return None
    start = j = k + len('value:"')
    while j < len(html) and html[j] != '"':
        j += 2 if html[j] == "\\" else 1
    try:
        return json.loads(js_unescape(html[start:j]))
    except ValueError:
        return None


def is_tweet(n: dict) -> bool:
    return "rest_id" in n and "core" in n and ("legacy" in n or "details" in n) and n.get("__typename", "Tweet") == "Tweet"


def walk_tweets(node):
    """Every tweet object in any X GraphQL answer, in order; quoted and retweeted originals are not descended into."""
    if isinstance(node, dict):
        if is_tweet(node):
            yield node
            return
        for k, v in node.items():
            if k not in SKIP_KEYS:
                yield from walk_tweets(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk_tweets(v)


def to_int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def created_iso(legacy: dict, details: dict) -> str | None:
    if legacy.get("created_at"):
        try:
            return datetime.strptime(legacy["created_at"], "%a %b %d %H:%M:%S %z %Y").astimezone(UTC).isoformat()
        except ValueError:
            return legacy["created_at"]
    if details.get("created_at_ms"):
        return iso(int(details["created_at_ms"]) // 1000)
    return None


def norm(t: dict) -> dict | None:
    """One tweet object (the legacy GraphQL shape or the newer counts/details shape) as a flat dict."""
    legacy, details, counts = t.get("legacy") or {}, t.get("details") or {}, t.get("counts") or {}
    user = ((t.get("core") or {}).get("user_results") or {}).get("result") or {}
    author = (user.get("core") or {}).get("screen_name") or (user.get("legacy") or {}).get("screen_name")
    long_text = (((t.get("note_tweet") or {}).get("note_tweet_results") or {}).get("result") or {}).get("text")
    text = long_text or details.get("full_text") or legacy.get("full_text") or ""
    if not author or not text or "retweeted_status_result" in legacy:
        return None
    return {
        "id": t["rest_id"],
        "author": author,
        "text": text,
        "created": created_iso(legacy, details),
        "likes": to_int(counts.get("favorite_count", legacy.get("favorite_count"))),
        "replies": to_int(counts.get("reply_count", legacy.get("reply_count"))),
        "retweets": to_int(counts.get("retweet_count", legacy.get("retweet_count"))),
        "quotes": to_int(counts.get("quote_count", legacy.get("quote_count"))),
        "bookmarks": to_int(counts.get("bookmark_count", legacy.get("bookmark_count"))),
        "views": to_int((t.get("views") or {}).get("count")),
        "lang": legacy.get("lang"),
        "parent": legacy.get("in_reply_to_status_id_str") or (t.get("reply_to_results") or {}).get("rest_id"),
        "conversation": legacy.get("conversation_id_str"),
    }


def tweets_in(data) -> list[dict]:
    seen, out = set(), []
    for t in walk_tweets(data):
        n = norm(t)
        if n and n["id"] not in seen:
            seen.add(n["id"])
            out.append(n)
    return out


def tweet_url(n: dict) -> str:
    # /i/status/<id> opens the same page and keeps the handle out of the URL, which Writer would not pseudonymize
    return f"https://x.com/i/status/{n['id']}"


def to_record(n: dict, root: dict, via: str, community: str | None = None) -> Record:
    """A post is the conversation root or its author's own continuation; a comment is somebody else's reply.
    parent_id is kept on both so a thread can be rebuilt."""
    is_reply = bool(n["parent"]) and n["author"] != root["author"] and n["id"] != root["id"]
    return Record(
        "x",
        "comment" if is_reply else "post",
        tweet_url(n),
        text=n["text"],
        id=n["id"],
        parent_id=n["parent"],
        thread_url=tweet_url(root),
        author=n["author"],
        created=n["created"],
        score=n["likes"],
        replies=n["replies"],
        views=n["views"],
        lang=n["lang"],
        community=community,
        via=via,
        extra={"retweets": n["retweets"], "quotes": n["quotes"], "bookmarks": n["bookmarks"]},
    )


# ---------- reading one status ----------


def fxtwitter_post(sid: str) -> dict | None:
    """The post alone (no replies) from fxtwitter, for when the page and GraphQL both fail."""
    status, body = fetch(f"https://api.fxtwitter.com/i/status/{sid}")
    if status != 200:
        return None
    t = json.loads(body).get("tweet") or {}
    if not t.get("text"):
        return None
    return {
        "id": str(t["id"]),
        "author": (t.get("author") or {}).get("screen_name") or "i",
        "text": t["text"],
        "created": iso(t.get("created_timestamp")),
        "likes": t.get("likes"),
        "replies": t.get("replies"),
        "retweets": t.get("retweets"),
        "quotes": t.get("quotes"),
        "bookmarks": t.get("bookmarks"),
        "views": t.get("views"),
        "lang": t.get("lang"),
        "parent": t.get("replying_to_status"),
        "conversation": None,
    }


def read_status(guest: Guest, sid: str) -> tuple[list[dict], str]:
    """Tweets of one status as the logged-out visitor sees them: (tweets with the focal one first, how)."""
    status, html = fetch(f"https://x.com/i/status/{sid}")
    data = conversation_from_page(html) if status == 200 else None
    found = tweets_in(data) if data else []
    if any(t["id"] == sid for t in found):
        found.sort(key=lambda t: t["id"] != sid)
        return found, "guest-page"
    variables = {"tweetId": sid, "withCommunity": False, "includePromotedContent": False, "withVoice": False}
    data = guest.gql("TweetResultByRestId", variables)
    found = tweets_in(data) if data else []
    if found:
        return found, "guest-api"
    post = fxtwitter_post(sid)
    return ([post], "fxtwitter") if post else ([], "")


def write_status(
    w: Writer, guest: Guest, sid: str, comments: int, seen: set[str], community: str | None = None
) -> tuple[int, int]:
    """Write a status and the replies a guest can see. Returns (posts, replies) newly written."""
    tweets, via = read_status(guest, sid)
    if not tweets:
        raise RuntimeError("no data (deleted, protected or blocked)")
    focal = tweets[0]
    by_id = {t["id"]: t for t in tweets}
    root = by_id.get(focal["conversation"] or "") or focal
    posts = replies = 0
    for n in tweets:
        if n["id"] in seen:
            continue
        rec = to_record(n, root, via, community)
        if rec.type == "comment" and replies >= comments:
            continue
        seen.add(n["id"])
        w.write(rec)
        replies += rec.type == "comment"
        posts += rec.type == "post"
    return posts, replies


def run_ids(w: Writer, ids: list[str], comments: int, community: str | None = None) -> None:
    guest, seen = Guest(), set()
    for i, sid in enumerate(ids, 1):
        try:
            posts, replies = write_status(w, guest, sid, comments, seen, community)
            log(f"  [{i}/{len(ids)}] status {sid}: {posts} posts, {replies} replies")
        except Exception as e:
            log(f"  skipped https://x.com/i/status/{sid}: {e}")
        time.sleep(0.4)


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    ids = []
    for u in urls:
        m = ID_RE.search(u)
        if m and m.group(1) not in ids:
            ids.append(m.group(1))
        elif not m:
            log(f"  skipped {u}: not a status url")
    run_ids(w, ids, comments)


# ---------- a profile's recent posts ----------


def collect_user(w: Writer, handle: str, limit: int = 20, comments: int = 100) -> None:
    """The latest `limit` original posts of one profile (replies and reposts are not in a guest timeline),
    each with the replies the logged-out page shows."""
    handle = handle.rstrip("/").lstrip("@").rsplit("/", 1)[-1]
    guest = Guest()
    user = guest.gql("UserByScreenName", {"screen_name": handle, "withSafetyModeUserFields": True})
    uid = ((user or {}).get("data", {}).get("user", {}).get("result") or {}).get("rest_id")
    if not uid:
        log(f"  skipped @{handle}: profile not found")
        return
    seen: set[str] = set()
    cursor, written = None, 0
    for _ in range(max(2, limit // 10 + 2)):
        variables = {"userId": uid, "count": 40, "includePromotedContent": False, "withVoice": True}
        if cursor:
            variables["cursor"] = cursor
        data = guest.gql("UserTweets", variables)
        if not data:
            log(f"  skipped @{handle}: the timeline is closed to guests")
            return
        try:
            instructions = data["data"]["user"]["result"]["timeline"]["timeline"]["instructions"]
        except (KeyError, TypeError):
            log(f"  stopped @{handle}: the timeline answer changed shape")
            return
        entries = [e for ins in instructions for e in ins.get("entries", [])]
        for n in tweets_in([e for e in entries if e.get("entryId", "").startswith("tweet-")]):
            if written >= limit or n["author"].lower() != handle.lower() or n["id"] in seen:
                continue
            seen.add(n["id"])
            w.write(to_record(n, n, "guest-api", f"@{handle}"))
            written += 1
            got = 0
            if comments > 0 and (n["replies"] or 0) > 0:
                try:
                    got = write_status(w, guest, n["id"], comments, seen, f"@{handle}")[1]
                except Exception as e:
                    log(f"  skipped replies of {tweet_url(n)}: {e}")
            log(f"  [{written}/{limit}] {n['id']}: {n['replies']} replies counted, {got} read")
            time.sleep(0.4)
        cursor = next((e["content"].get("value") for e in entries if e.get("entryId", "").startswith("cursor-bottom")), None)
        if written >= limit or not cursor:
            break


# ---------- keyword discovery without X search ----------


def search_ids(page, query: str, limit: int, max_pages: int = 20) -> list[str]:
    """Status ids found by DuckDuckGo's HTML results for `site:x.com` queries. A search engine, so this finds
    what it has indexed (popular and older posts), not everything said lately."""
    ids: dict[str, str] = {}
    variants = [f"site:x.com inurl:status {query}", f"site:x.com {query}", f"site:twitter.com inurl:status {query}"]
    for q in variants:
        page.goto("https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(q), wait_until="domcontentloaded")
        for _ in range(max_pages):
            for handle, sid in STATUS_RE.findall(page.content()):
                ids.setdefault(sid, handle)
            more = page.query_selector("input[value='Next']")
            if len(ids) >= limit or not more:
                break
            more.click()
            page.wait_for_timeout(2500)
        log(f"  search '{q}': {len(ids)} statuses so far")
        if len(ids) >= limit:
            break
    return list(ids)[:limit]


def collect(w: Writer, query: str, limit: int = 10, comments: int = 100, logged_in: bool | None = None, **options) -> None:
    """Posts about `query` and their replies. Logged in (see login()) it uses X's own live search; otherwise
    it finds statuses through a web search engine and reads each one with its guest-visible replies."""
    if logged_in is None:
        logged_in = LOGGED_IN_MARK.exists()
    if logged_in:
        collect_logged_in(w, query, limit, comments)
        return
    try:
        with browser("en-US") as page:
            ids = search_ids(page, query, limit)
    except Exception as e:
        log(f"  search engine step failed: {e}")
        ids = []
    if not ids:
        log("  no statuses found for this search (the search engine may be blocking; try again later or use login())")
        return
    log(f"  {len(ids)} statuses found for '{query}'")
    run_ids(w, ids, comments)


# ---------- the logged-in path (UNTESTED) ----------


def login() -> None:
    """Open a visible window so you can log in to X by hand (a secondary account). The session is kept in
    ~/.social-listen/x-profile. Close the window when the feed shows. UNTESTED."""
    private_dir(X_PROFILE)
    with browser("en-US", headless=False, profile=X_PROFILE) as page:
        page.goto("https://x.com/i/flow/login")
        log("Log in to X with a secondary account, then close the window when the feed shows.")
        logged = False
        while True:
            try:
                page.wait_for_timeout(2000)
                logged = logged or any(c["name"] == "auth_token" for c in page.context.cookies("https://x.com"))
            except Exception:  # the window was closed
                break
        if logged:
            LOGGED_IN_MARK.write_text(datetime.now(UTC).isoformat())
            log("Logged in. collect() will now use X's live search.")
        else:
            LOGGED_IN_MARK.unlink(missing_ok=True)
            log("No login detected; collect() keeps using the logged-out path.")


def capture(page) -> list:
    """Collect the JSON of every GraphQL answer the page receives from now on."""
    bucket: list = []

    def on_response(r):
        if "/graphql/" in r.url and r.status == 200:
            try:
                bucket.append(r.json())
            except Exception:
                pass

    page.on("response", on_response)
    return bucket


def scroll_until(page, bucket: list, count, target: int, rounds: int = 40) -> None:
    last, still = -1, 0
    for _ in range(rounds):
        have = count(bucket)
        if have >= target:
            return
        still = still + 1 if have == last else 0
        if still >= 4:
            return
        last = have
        page.mouse.wheel(0, 3500)
        page.wait_for_timeout(1500)


def collect_logged_in(w: Writer, query: str, limit: int, comments: int) -> None:
    """x.com/search?f=live read through the page's own GraphQL answers, then each post's full reply list.
    UNTESTED: written against the shape of the guest answers; degrades to the logged-out path when the
    profile is not logged in."""
    seen: set[str] = set()
    with browser("en-US", profile=X_PROFILE) as page:
        bucket = capture(page)
        page.goto(f"https://x.com/search?q={urllib.parse.quote(query)}&src=typed_query&f=live", wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        if "/i/flow/login" in page.url or page.query_selector("a[href='/login']"):
            log("  x: not logged in, falling back to the logged-out path (run login() to fix)")
            LOGGED_IN_MARK.unlink(missing_ok=True)
            fallback = True
        else:
            fallback = False
            scroll_until(page, bucket, lambda b: len(tweets_in(b)), limit)
            posts = [t for t in tweets_in(bucket) if not t["parent"]][:limit]
            log(f"  {len(posts)} live posts for '{query}'")
            for i, n in enumerate(posts, 1):
                seen.add(n["id"])
                w.write(to_record(n, n, "browser"))
                got = read_replies_logged_in(w, page, n, comments, seen) if comments > 0 and (n["replies"] or 0) > 0 else 0
                log(f"  [{i}/{len(posts)}] {n['id']}: {n['replies']} replies counted, {got} read")
    if fallback:
        collect(w, query, limit, comments, logged_in=False)


def read_replies_logged_in(w: Writer, page, post: dict, comments: int, seen: set[str]) -> int:
    bucket = capture(page)
    page.goto(tweet_url(post), wait_until="domcontentloaded")
    page.wait_for_timeout(4000)

    def replies_of(b):
        return len([t for t in tweets_in(b) if t["id"] != post["id"]])

    scroll_until(page, bucket, replies_of, comments, rounds=25)
    got = 0
    for n in tweets_in(bucket):
        if n["id"] == post["id"] or n["id"] in seen or got >= comments:
            continue
        seen.add(n["id"])
        w.write(to_record(n, post, "browser"))
        got += 1
    return got
