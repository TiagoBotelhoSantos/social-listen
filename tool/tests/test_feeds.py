"""Offline tests for feeds.py: RSS, Atom and JSON Feed parsing, discovery rules and record shaping on invented data."""

# ruff: noqa: E501
import json

from social_listen import feeds, web
from social_listen.common import Writer

RSS = b"""<?xml version="1.0"?><rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>The Show</title>
<item><title>Ep 1</title><link>https://show.test/1</link><guid>g1</guid><pubDate>Mon, 02 Nov 2026 09:00:00 GMT</pubDate>
<description>Short notes</description><content:encoded><![CDATA[<p>Full <b>notes</b></p><p>Second paragraph</p>]]></content:encoded>
<enclosure url="https://cdn.show.test/1.mp3" type="audio/mpeg" length="1"/><itunes:duration>01:02:03</itunes:duration></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Blog</title>
<entry><title>Post</title><id>tag:x,1</id><link href="https://blog.test/p"/><updated>2026-10-01T12:00:00Z</updated>
<author><name>Ana</name></author><summary>Sum</summary></entry></feed>"""

JSON_FEED = json.dumps(
    {
        "version": "https://jsonfeed.org/version/1.1",
        "title": "JF",
        "items": [
            {
                "id": "1",
                "url": "https://jf.test/1",
                "title": "T",
                "content_html": "<p>Body</p>",
                "date_published": "2026-09-01T00:00:00Z",
                "authors": [{"name": "Bo"}],
            }
        ],
    }
).encode()


def test_rss_entry_prefers_longer_content_and_reads_enclosure():
    e = feeds.parse_entries(RSS)[0]
    assert e["feed_title"] == "The Show" and e["title"] == "Ep 1"
    assert web.html_to_text(e["html"]) == "Full notes\n\nSecond paragraph"
    assert e["enclosures"][0] == {"url": "https://cdn.show.test/1.mp3", "type": "audio/mpeg"}
    assert e["published"].startswith("2026-11-02T09:00:00")


def test_atom_and_json_feed():
    a = feeds.parse_entries(ATOM)[0]
    assert (a["author"], a["link"], a["html"]) == ("Ana", "https://blog.test/p", "Sum")
    j = feeds.parse_entries(JSON_FEED)[0]
    assert (j["author"], j["link"], j["feed_title"]) == ("Bo", "https://jf.test/1", "JF")


def test_looks_like_feed():
    assert feeds.looks_like_feed(RSS) and feeds.looks_like_feed(ATOM) and feeds.looks_like_feed(JSON_FEED)
    assert not feeds.looks_like_feed(b"<!doctype html><html><body>hi</body></html>")


def test_duration_minutes():
    assert feeds.duration_minutes("01:02:03") == 62.05
    assert feeds.duration_minutes("90") == 1.5
    assert feeds.duration_minutes("n/a") is None and feeds.duration_minutes(None) is None


def test_write_entry_without_network(tmp_path):
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    e = feeds.parse_entries(RSS)[0]
    assert feeds.write_entry(w, e, "https://show.test/feed", False, None, False, 90, "en")
    w.close()
    rec = json.loads((tmp_path / "o.jsonl").read_text())
    assert (rec["platform"], rec["type"], rec["community"], rec["via"]) == ("feed", "article", "The Show", "rss")
    assert rec["extra"]["audio"] == "https://cdn.show.test/1.mp3" and rec["extra"]["minutes"] == 62
    assert rec["text"].startswith("Full notes")


def test_empty_entry_is_skipped(tmp_path):
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    e = {
        "id": "x",
        "title": "t",
        "link": "",
        "author": None,
        "published": None,
        "html": "",
        "enclosures": [],
        "duration": None,
        "feed_title": "F",
    }
    assert not feeds.write_entry(w, e, "https://f.test/feed", False, None, False, 90, None)
