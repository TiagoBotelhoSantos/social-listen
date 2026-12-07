# ruff: noqa: E501
from social_listen import telegram
from social_listen.common import Writer

PAGE = """
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" data-post="canal_x/12" data-view="abc">
<div class="tgme_widget_message_author accent_color"><a class="tgme_widget_message_owner_name" href="https://t.me/canal_x"><span dir="auto">Canal X</span></a></div>
<a class="tgme_widget_message_reply" href="https://t.me/canal_x/10"><div>antiga</div></a>
<div class="tgme_widget_message_text js-message_text" dir="auto">Linha um<br/>com &quot;aspas&quot; <a href="https://e.x">link</a></div>
<div class="tgme_widget_message_reactions js-message_reactions"><span class="tgme_reaction"><tg-emoji></tg-emoji>1.2K</span><span class="tgme_reaction">30</span></div>
<span class="tgme_widget_message_views">19.5K</span><a class="tgme_widget_message_date" href="https://t.me/canal_x/12"><time datetime="2026-05-06T07:08:09+00:00" class="time">07:08</time></a>
</div></div>
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" data-post="canal_x/13" data-view="abc">
<a class="tgme_widget_message_photo_wrap" href="https://t.me/canal_x/13"></a>
<span class="tgme_widget_message_views">842</span><time datetime="2026-05-07T07:08:09+00:00" class="time">07:08</time>
</div></div>
"""

COMMENTS = """
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message js-widget_message" data-post-id="169">
<div class="tgme_widget_message_author accent_color"><span class="tgme_widget_message_author_name"><span dir="auto" class="name color0"></span></span></div>
<div class="tgme_widget_message_text js-message_text" dir="auto">Ola</div>
<a class="tgme_widget_message_date" href="https://t.me/canal_x/12?comment=169"><time datetime="2026-05-06T09:00:00+00:00">x</time></a></div></div>
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message js-widget_message" data-post-id="170">
<a class="tgme_widget_message_reply js-reply_to" data-reply-to="169" href="#"></a>
<div class="tgme_widget_message_text js-message_text" dir="auto">Resposta</div>
<time datetime="2026-05-06T09:30:00+00:00">x</time></div></div>
"""


def test_count():
    assert telegram.count("19.5K") == 19500 and telegram.count("1.2M") == 1_200_000 and telegram.count("842") == 842
    assert telegram.count("edited") is None


def test_parse_posts():
    a, b = telegram.parse_posts(PAGE)
    assert (a["channel"], a["id"], a["views"], a["reactions"]) == ("canal_x", 12, 19500, 1230)
    assert a["text"] == 'Linha um\ncom "aspas" link' and a["reply_to"] == "10" and a["title"] == "Canal X"
    assert a["date"] == "2026-05-06T07:08:09+00:00"
    assert b["text"] == "" and b["has_media"] and b["views"] == 842 and b["reactions"] is None


def test_shape_post_and_comment():
    p = telegram.parse_posts(PAGE)[0]
    r = telegram.shape_post(p)
    assert r.url == "https://t.me/canal_x/12" and r.views == 19500 and r.score == 1230 and r.community == "Canal X"
    c1, c2 = telegram.parse_comments(COMMENTS)
    assert c2["reply_to"] == "169" and c1["reply_to"] is None and c1["author"] is None
    rc = telegram.shape_comment(c2, p)
    assert rc.parent_id == "canal_x/12?comment=169" and rc.thread_url == "https://t.me/canal_x/12"
    assert telegram.shape_comment(c1, p).parent_id == "canal_x/12"


def test_channel_posts_pages_back_and_stops(monkeypatch):
    urls = []

    def fake(url, tries=3):
        urls.append(url)
        return PAGE if len(urls) == 1 else ""

    monkeypatch.setattr(telegram, "fetch", fake)
    monkeypatch.setattr(telegram, "PAGE_PAUSE", 0)
    got = list(telegram.channel_posts("canal_x", "menopausa"))
    assert [p["id"] for p in got] == [13, 12]
    assert "q=menopausa" in urls[0] and "before=12" in urls[1]


def test_discover_ranks_channels(monkeypatch):
    page = """
<li class="search-result"><div title="post"></div><p class="search-result-title"><a href="https://t.me/aaaa_ch/5"></a></p></li>
<li class="search-result"><div title="post"></div><p class="search-result-title"><a href="https://t.me/aaaa_ch/6"></a></p></li>
<li class="search-result"><div title="group"></div><p class="search-result-title"><a href="https://t.me/bbbb_ch">x</a></p></li>
"""
    monkeypatch.setattr(telegram, "fetch", lambda url, tries=3: page if "p=1" in url else "")
    monkeypatch.setattr(telegram, "PAGE_PAUSE", 0)
    monkeypatch.setattr(telegram, "web_channels", lambda q, n: ["aaaa_ch", "cccc_ch"])
    assert telegram.discover("q", max_channels=3) == ["bbbb_ch", "aaaa_ch", "cccc_ch"]


def test_collect_with_given_channels(monkeypatch, tmp_path):
    def fake(url, tries=3):
        return COMMENTS if "embed=1" in url else PAGE

    monkeypatch.setattr(telegram, "fetch", fake)
    monkeypatch.setattr(telegram, "PAGE_PAUSE", 0)
    w = Writer(tmp_path / "o.jsonl")
    telegram.collect(w, "q", limit=2, comments=5, channels=["canal_x"])
    assert w.counts == {"telegram/post": 2, "telegram/comment": 4}


def test_collect_urls_rejects_foreign_url(tmp_path):
    w = Writer(tmp_path / "o.jsonl")
    telegram.collect_urls(w, ["https://example.com/x/1"])
    assert w.counts == {}


def test_channel_of_reads_every_t_me_form():
    from social_listen.telegram import channel_of

    assert channel_of("https://t.me/s/somechannel?before=12") == "somechannel"
    assert channel_of("https://t.me/somechannel/845") == "somechannel"
    assert channel_of("https://t.me/somechannel") == "somechannel"
    assert channel_of("https://t.me/+AbCdEf123") is None
    assert channel_of("https://t.me/joinchat/xyz") is None
    assert channel_of("https://example.com/somechannel") is None
