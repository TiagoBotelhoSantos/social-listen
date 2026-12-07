from social_listen import bluesky
from social_listen.common import Writer


def post(rkey, text, likes=0, replies=0, handle="ana.example.com", reply_parent=None):
    rec = {"text": text, "createdAt": "2026-01-02T03:04:05.000Z", "langs": ["pt"]}
    if reply_parent:
        rec["reply"] = {"parent": {"uri": reply_parent}, "root": {"uri": reply_parent}}
    return {
        "uri": f"at://did:plc:abc/app.bsky.feed.post/{rkey}",
        "cid": "cid1",
        "author": {"handle": handle},
        "record": rec,
        "likeCount": likes,
        "repostCount": 2,
        "replyCount": replies,
        "quoteCount": 1,
    }


def test_shape_post():
    r = bluesky.shape(post("k1", "ola", likes=5, replies=2))
    assert r.platform == "bluesky" and r.type == "post"
    assert r.url == "https://bsky.app/profile/ana.example.com/post/k1"
    assert (r.score, r.replies, r.lang, r.author) == (5, 2, "pt", "ana.example.com")
    assert r.extra == {"reposts": 2, "quotes": 1, "cid": "cid1"}
    assert r.created.startswith("2026-01-02T03:04:05")


def test_shape_comment_links_thread():
    root = post("root", "q")
    c = bluesky.shape(post("c1", "r", handle="bo.example.com", reply_parent=root["uri"]), "comment", thread=root)
    assert c.type == "comment" and c.parent_id == root["uri"]
    assert c.thread_url.endswith("/post/root")


def test_walk_replies_caps_and_skips_blocked():
    root = {
        "replies": [
            {"post": post("a", "1"), "replies": [{"post": post("b", "2")}, {"$type": "blocked"}]},
            {"$type": "notFound"},
            {"post": post("c", "3")},
        ]
    }
    out: list = []
    bluesky.walk_replies(root, {}, out, 10)
    assert [p["uri"][-1] for p in out] == ["a", "b", "c"]
    capped: list = []
    bluesky.walk_replies(root, {}, capped, 2)
    assert len(capped) == 2


def test_collect_urls_rejects_foreign_url(tmp_path):
    w = Writer(tmp_path / "o.jsonl")
    bluesky.collect_urls(w, ["https://example.com/x"])
    assert w.counts == {}


def test_collect_uses_search_and_thread(monkeypatch, tmp_path):
    calls = []

    def fake(method, params, tries=4):
        calls.append(method)
        if method == "app.bsky.feed.searchPosts":
            return {"posts": [post("k1", "t", replies=1)]}
        return {"thread": {"post": post("k1", "t"), "replies": [{"post": post("k2", "re", reply_parent="x")}]}}

    monkeypatch.setattr(bluesky, "xrpc", fake)
    monkeypatch.setattr(bluesky, "PAGE_PAUSE", 0)
    w = Writer(tmp_path / "o.jsonl")
    bluesky.collect(w, "q", limit=5, comments=10, sort="latest")
    assert w.counts == {"bluesky/post": 1, "bluesky/comment": 1}
    assert calls[:2] == ["app.bsky.feed.searchPosts", "app.bsky.feed.getPostThread"]


def test_search_windows_slides_until_instead_of_cursor(monkeypatch):
    seen_params = []
    pages = [
        [post("a", "1"), post("b", "2")],
        [post("c", "3")],
        [],
    ]

    def fake(method, params, tries=4):
        seen_params.append(params)
        return {"posts": pages[len(seen_params) - 1], "cursor": "ignored"}

    monkeypatch.setattr(bluesky, "xrpc", fake)
    monkeypatch.setattr(bluesky, "PAGE_PAUSE", 0)
    got = list(bluesky.search_windows({"q": "x"}, 10, "latest"))
    assert [p["uri"][-1] for p in got] == ["a", "b", "c"]
    assert all("cursor" not in p for p in seen_params)
    assert seen_params[1]["until"] <= seen_params[0]["until"]
