"""Offline tests for the X collector: parsing and record shaping on invented fixtures. No network."""

import json

from social_listen import x
from social_listen.common import Writer


def tweet(rest_id, author, text, likes=0, replies=0, parent=None, conv=None, shape="new", views=None):
    user = {"result": {"core": {"screen_name": author}}}
    t = {"__typename": "Tweet", "rest_id": rest_id, "core": {"user_results": user}}
    if shape == "new":
        t["counts"] = {"favorite_count": likes, "reply_count": replies, "retweet_count": 2, "quote_count": 1, "bookmark_count": 3}
        t["details"] = {"full_text": text, "created_at_ms": 1796398774000}
        t["legacy"] = {"lang": "en"}
        if parent:
            t["reply_to_results"] = {"rest_id": parent}
        if views:
            t["views"] = {"count": str(views)}
    else:
        t["legacy"] = {
            "full_text": text,
            "favorite_count": likes,
            "reply_count": replies,
            "retweet_count": 2,
            "quote_count": 1,
            "bookmark_count": 3,
            "created_at": "Tue Nov 17 01:15:00 +0000 2026",
            "lang": "pt",
            "in_reply_to_status_id_str": parent,
            "conversation_id_str": conv,
        }
    return t


def conversation():
    root = tweet("100", "alice", "invented root post", likes=9, replies=2, views=1234)
    reply = tweet("101", "bob", "@alice invented reply", likes=1, parent="100", views=10)
    own = tweet("102", "alice", "invented second part of the thread", parent="100")
    return {
        "data": {
            "threaded": {
                "instructions": [
                    {"entries": [{"content": {"tweet_results": {"rest_id": "100", "result": root}}}]},
                    {"entries": [{"content": {"items": [{"item": {"tweet_results": {"result": reply}}}, {"x": own}]}}]},
                ]
            }
        }
    }


def test_tweets_in_reads_both_shapes_and_skips_duplicates():
    data = [conversation(), conversation(), {"result": tweet("7", "carol", "invented legacy", likes=5, shape="legacy", conv="7")}]
    found = x.tweets_in(data)
    assert [t["id"] for t in found] == ["100", "101", "102", "7"]
    root = found[0]
    counts = (root["likes"], root["replies"], root["retweets"], root["quotes"], root["bookmarks"], root["views"])
    assert counts == (9, 2, 2, 1, 3, 1234)
    assert root["created"].startswith("2026-12-04")
    assert found[3]["created"] == "2026-11-17T01:15:00+00:00" and found[3]["lang"] == "pt"


def test_quoted_and_retweeted_originals_are_not_read_as_tweets():
    outer = tweet("1", "dave", "invented quote", shape="legacy")
    outer["quoted_status_result"] = {"result": tweet("2", "erin", "invented quoted original", shape="legacy")}
    retweet = tweet("3", "dave", "RT @erin: invented", shape="legacy")
    retweet["legacy"]["retweeted_status_result"] = {"result": tweet("4", "erin", "invented original", shape="legacy")}
    assert [t["id"] for t in x.tweets_in([outer, retweet])] == ["1"]


def test_records_post_vs_comment(tmp_path):
    found = x.tweets_in(conversation())
    root = found[0]
    w = Writer(tmp_path / "x.jsonl", keep_authors=True)
    for n in found:
        w.write(x.to_record(n, root, "guest-page"))
    w.close()
    rows = [json.loads(line) for line in (tmp_path / "x.jsonl").read_text().splitlines()]
    assert [r["type"] for r in rows] == ["post", "comment", "post"]
    reply = rows[1]
    assert reply["parent_id"] == "100" and reply["thread_url"] == rows[0]["url"] == "https://x.com/i/status/100"
    assert reply["score"] == 1 and reply["views"] == 10 and reply["extra"] == {"retweets": 2, "quotes": 1, "bookmarks": 3}
    assert rows[0]["platform"] == "x" and rows[0]["replies"] == 2 and rows[0]["via"] == "guest-page"


def test_url_does_not_carry_the_handle():
    assert "alice" not in x.tweet_url(x.tweets_in(conversation())[0])


def test_conversation_from_page_unescapes_javascript_string():
    inner = {"data": {"threaded_conversation_with_injections_v2": {"text": 'café \U0001f600 "quoted"'}}}
    compact = json.dumps(inner, ensure_ascii=False, separators=(",", ":"))
    literal = json.dumps(compact, ensure_ascii=True)[1:-1].replace("'", "\\'")
    literal = literal.replace("\\ud83d\\ude00", "\\uD83D\\uDE00")
    html = f'<script>result:$R[1]={{kind:"Result.Ok",value:"{literal}"}},next:"x"</script>'
    assert x.conversation_from_page(html) == inner
    assert x.conversation_from_page("<html>no data</html>") is None


def test_js_unescape_handles_hex_and_surrogate_pairs():
    assert x.js_unescape(r"a\x26b 😀 \n\'") == "a&b \U0001f600 \n'"


def test_status_ids_from_urls_and_search_results():
    assert x.ID_RE.search("https://x.com/someone/status/12345?s=20").group(1) == "12345"
    html = 'href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fx.com%2Fsomeone%2Fstatus%2F777"> https://twitter.com/other/status/888'
    assert x.STATUS_RE.findall(html) == [("someone", "777"), ("other", "888")]


def test_discover_ops_reads_query_ids(monkeypatch):
    bundle = 'a={queryId:"NEWID123",operationName:"UserTweets",operationType:"query"}'
    pages = {
        "https://x.com/i/tweetdeck": '<script src="https://abs.twimg.com/responsive-web/client-web/main.abc123.js"></script>',
        "https://abs.twimg.com/responsive-web/client-web/main.abc123.js": bundle,
    }
    monkeypatch.setattr(x, "fetch", lambda url, *a, **k: (200, pages[url]))
    monkeypatch.setattr(x, "_ops", {})
    ops = x.discover_ops()
    assert ops["UserTweets"] == "NEWID123" and ops["UserByScreenName"] == x.FALLBACK_OPS["UserByScreenName"]


def test_guest_gql_fills_missing_variables_and_reports_closed_operations(monkeypatch):
    calls = []

    def fake_fetch(url, headers=None, data=None, tries=3):
        if "activate" in url:
            return 200, '{"guest_token": "1"}'
        calls.append(url)
        if "Closed" in url:
            return 404, ""
        if "needed" not in urllib_unquote(url):
            return 422, '{"errors":[{"message":"must be defined","path":["variable","needed"]}]}'
        return 200, '{"ok": true}'

    monkeypatch.setattr(x, "fetch", fake_fetch)
    monkeypatch.setattr(x, "_ops", {"Open": "id1", "Closed": "id2"})
    g = x.Guest()
    assert g.gql("Open", {"a": 1}) == {"ok": True} and len(calls) == 2
    assert g.gql("Closed", {}) is None
    assert g.gql("Missing", {}) is None


def urllib_unquote(s):
    import urllib.parse

    return urllib.parse.unquote(s)
