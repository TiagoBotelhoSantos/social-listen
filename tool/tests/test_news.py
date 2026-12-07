"""Offline tests for news.py: RSS shaping and Google News id decoding on invented data."""

import base64

from social_listen import news

GOOGLE_RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>q</title>
<item><title>Fog lifts for some - Example Daily</title><link>https://news.google.com/rss/articles/CBMiNEXAMPLE?oc=5</link>
<pubDate>Thu, 19 Nov 2026 08:00:00 GMT</pubDate><source url="https://exampledaily.test">Example Daily</source></item>
<item><title>No source here</title><link>https://news.google.com/rss/articles/CBMiOTHER</link><pubDate>garbage</pubDate></item>
</channel></rss>"""

BING_RSS = b"""<?xml version="1.0"?><rss version="2.0" xmlns:News="https://www.bing.com/news"><channel><title>q</title>
<item><title>Bing story</title><link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fpaper.test%2fa%3fid%3d1&amp;c=9</link>
<pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate><News:Source>Paper</News:Source></item></channel></rss>"""


def test_google_rss_items_strip_source_suffix_and_parse_dates():
    items = news.parse_news(GOOGLE_RSS, "google-news")
    assert items[0]["title"] == "Fog lifts for some"
    assert items[0]["source"] == "Example Daily"
    assert items[0]["source_url"] == "https://exampledaily.test"
    assert items[0]["published"].startswith("2026-11-19T08:00:00")
    assert items[1]["published"] is None and items[1]["source"] == ""


def test_bing_link_carries_the_real_url():
    items = news.parse_news(BING_RSS, "bing-news")
    assert news.bing_real_url(items[0]["link"]) == "https://paper.test/a?id=1"
    assert news.bing_real_url("https://plain.test/x") == "https://plain.test/x"


def test_google_id_and_old_format_decoding():
    assert news.google_id("https://news.google.com/rss/articles/CBMiABC?oc=5") == "CBMiABC"
    raw = b'\x08\x13"\x1ahttps://old.test/story-1\xd2\x01\x00'
    gid = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    assert news.decode_old(gid) == "https://old.test/story-1"


def test_new_format_id_has_no_offline_url():
    raw = b'\x08\x13"\xa4\x01AU_yqLinventedtokenwithoutanyurl'
    assert news.decode_old(base64.urlsafe_b64encode(raw).decode().rstrip("=")) is None
