"""Offline tests for forums.py: HTML profiles, Discourse shaping, discovery parsing. Synthetic fixtures only."""

import json

from social_listen import forums
from social_listen.common import Writer

PHPBB = """<html><body><h2 class="topic-title"><a href="#">Invented thread title</a></h2>
<div class="post bg2" id="p11"><div class="postbody"><p class="author"><time datetime="2026-01-02T03:04:05+00:00">x</time></p>
<div class="content">First invented words.<br>Second line.<blockquote>quoted words</blockquote></div></div>
<dl class="postprofile"><dt><a class="username" href="#">alice_x</a></dt></dl></div>
<div class="post bg1" id="p12"><div class="postbody"><div class="content">Reply invented.</div></div>
<dl class="postprofile"><dt><a class="username-coloured" href="#">bob_y</a></dt></dl></div>
<ul><li class="next"><a href="/viewtopic.php?t=1&amp;start=2" rel="next">Next</a></li></ul></body></html>"""

XENFORO = """<html id="XF"><body><h1 class="p-title-value">Invented XF</h1>
<article class="message message--post" data-author="carol"
 id="js-post-5"><time class="u-dt" datetime="2026-02-01T00:00:00+0000"></time>
<div class="bbWrapper">Hello invented.<blockquote>old</blockquote></div>
<div class="reactionsBar"><a class="reactionSummary"><bdi>7</bdi></a></div></article>
<a class="pageNav-jump pageNav-jump--next" href="/threads/x.1/page-2">Next</a></body></html>"""

MUMSNET = """<html><body><h1>Invented board thread</h1>
<div data-reply-id="900" data-block-username="Widget" x-data="postOptionsMenu({ id: 900, username: 'Widget' })">
<div class="font-bold">Widget · <span>30/11/2026 21:13</span></div><div class="post-body"><p>Invented body one.</p></div></div>
<div data-reply-id="901"
 x-data="postOptionsMenu({ id: 901, username: 'Gadget' })"><div class="post-body"><p>Invented body two.</p></div></div>
<a href="/talk/x/1-slug?page=2">2</a><a href="/talk/x/1-slug?page=3">3</a></body></html>"""

DISCOURSE_TOPIC = {
    "slug": "invented-topic",
    "title": "Invented topic",
    "post_stream": {
        "stream": [1, 2],
        "posts": [
            {
                "id": 1,
                "post_number": 1,
                "username": "u1",
                "created_at": "2026-03-01T00:00:00Z",
                "cooked": "<p>Root text</p>",
                "actions_summary": [{"id": 2, "count": 4}],
            },
            {
                "id": 2,
                "post_number": 2,
                "username": "u2",
                "created_at": "2026-03-02T00:00:00Z",
                "cooked": "<aside class='quote'>x</aside><p>Answer text</p>",
                "reply_to_post_number": 1,
            },
        ],
    },
}


def test_html_text_drops_quotes_and_keeps_breaks():
    assert forums.html_text("<p>a</p><p>b<br>c</p><blockquote>q</blockquote>") == "a\n\nb\nc"
    assert forums.html_text("<p>a</p><blockquote>q</blockquote>", drop_quotes=False) == "a\n\nq"


def test_parse_date_reads_day_first():
    assert forums.parse_date("30/11/2026 21:13").startswith("2026-11-30T21:13")
    assert forums.parse_date("2026-01-02T03:04:05+00:00") == "2026-01-02T03:04:05+00:00"
    assert forums.parse_date(None) is None


def test_phpbb_profile_reads_posts_authors_and_next_page():
    r = forums.parse_thread_html(PHPBB, "https://f.example/viewtopic.php?t=1", "phpbb")
    assert r["title"] == "Invented thread title"
    assert [p["author"] for p in r["posts"]] == ["alice_x", "bob_y"]
    assert r["posts"][0]["text"] == "First invented words.\nSecond line."
    assert r["posts"][0]["created"] == "2026-01-02T03:04:05+00:00"
    assert r["next"] == "https://f.example/viewtopic.php?t=1&start=2"


def test_xenforo_profile_reads_author_attribute_and_reactions():
    r = forums.parse_thread_html(XENFORO, "https://f.example/threads/x.1/", "xenforo")
    assert r["posts"][0]["author"] == "carol" and r["posts"][0]["score"] == 7
    assert r["posts"][0]["text"] == "Hello invented."
    assert r["next"] == "https://f.example/threads/x.1/page-2"
    assert forums.detect_engine("https://f.example/", XENFORO) == "xenforo"


def test_mumsnet_profile_picks_the_following_page_only():
    r = forums.parse_thread_html(MUMSNET, "https://www.mumsnet.com/talk/x/1-slug", "mumsnet")
    assert [p["author"] for p in r["posts"]] == ["Widget", "Gadget"]
    assert r["posts"][0]["created"].startswith("2026-11-30T21:13")
    assert r["next"] == "https://www.mumsnet.com/talk/x/1-slug?page=2"
    r3 = forums.parse_thread_html(MUMSNET, "https://www.mumsnet.com/talk/x/1-slug?page=2", "mumsnet")
    assert r3["next"].endswith("page=3")


def test_jsonld_fallback_reads_discussion_posting():
    ld = {
        "@type": "DiscussionForumPosting",
        "headline": "T",
        "articleBody": "root",
        "author": {"name": "a"},
        "datePublished": "2026-01-01",
        "comment": [{"text": "c1", "author": {"name": "b"}}],
    }
    html = f'<script type="application/ld+json">{json.dumps(ld)}</script>'
    r = forums.parse_jsonld_thread(html)
    assert r["title"] == "T" and [p["text"] for p in r["posts"]] == ["root", "c1"]


def test_write_posts_first_is_post_rest_are_comments(tmp_path):
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    posts = [
        {"id": "1", "author": "a", "text": "root", "created": None, "score": 3},
        {"id": "2", "author": "b", "text": "reply", "created": None, "score": None},
    ]
    n = forums.write_posts(w, "https://f.example/t/1", "Title", posts, "f.example", "html", 10)
    w.close()
    rows = [json.loads(line) for line in (tmp_path / "o.jsonl").read_text().splitlines()]
    assert n == 1 and [r["type"] for r in rows] == ["post", "comment"]
    assert rows[0]["platform"] == "forum" and rows[0]["text"].startswith("Title\n\nroot")
    assert rows[1]["parent_id"] == "f.example:1" and rows[1]["community"] == "f.example"


def test_discourse_thread_shapes_posts(monkeypatch, tmp_path):
    monkeypatch.setattr(forums, "http_json", lambda url, **k: DISCOURSE_TOPIC)
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    assert forums.discourse_thread(w, "https://d.example", 7, 10) == 1
    w.close()
    rows = [json.loads(line) for line in (tmp_path / "o.jsonl").read_text().splitlines()]
    assert rows[0]["score"] == 4 and rows[1]["text"] == "Answer text" and rows[1]["parent_id"] == "d.example:1"
    assert rows[1]["url"] == "https://d.example/t/invented-topic/7/2"


def test_web_search_unwraps_duckduckgo_links_and_ranks_threads_first(monkeypatch):
    html = (
        '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fa.example%2Fabout&amp;rut=1">x</a>'
        '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fb.example%2Fviewtopic.php%3Ft%3D5&amp;rut=2">y</a>'
        '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.reddit.com%2Fr%2Fx&amp;rut=3">z</a>'
    )
    monkeypatch.setattr(forums, "http_get", lambda url, **k: (200, html))
    assert forums.web_search("q") == ["https://b.example/viewtopic.php?t=5", "https://a.example/about"]


def test_thread_urls_are_told_from_listings():
    from social_listen.forums import is_thread

    for u in (
        "https://forum.example.com/threads/hot-flashes.12345/",
        "https://forum.example.com/t/some-topic/806760",
        "https://www.mumsnet.com/talk/menopause/5123456-title",
        "https://forum.example.com/viewtopic.php?f=2&t=99",
        "https://www.inspire.com/groups/some-group/discussion/some-title/",
    ):
        assert is_thread(u), u
    for u in ("https://www.mumsnet.com/talk/menopause", "https://example.com/forum", "https://example.com/community/"):
        assert not is_thread(u), u


def test_thread_links_follow_a_listing_with_matching_titles_first():
    from social_listen.forums import thread_links

    html = """
    <a href="/threads/garden-party.1/">Garden party</a>
    <a href="/threads/night-sweats-again.2/">Night sweats and perimenopause</a>
    <a href="https://other.example/threads/x.3/">elsewhere</a>
    <a href="/members/someone/">profile</a>"""
    got = thread_links(html, "https://forum.example.com/forums/health/", "perimenopause night sweats", 5)
    assert got == ["https://forum.example.com/threads/night-sweats-again.2/", "https://forum.example.com/threads/garden-party.1/"]
