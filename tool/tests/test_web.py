"""Offline tests for web.py: search-page parsing, link decoding and article shaping on invented fixtures."""

# ruff: noqa: E501
import base64
import json

from social_listen import web
from social_listen.common import Writer

DDG = """<html><body>
<div class="result results_links web-result"><h2><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa-post&amp;rut=x">First   post</a></h2>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa-post">A short
 snippet</a></div>
<div class="result result--ad"><a class="result__a" href="//duckduckgo.com/y.js?ad=1">An ad</a></div>
<div class="result"><h2><a class="result__a" href="https://blog.test/b">Second</a></h2></div>
</body></html>"""

LITE = """<table><tr><td><a href="//duckduckgo.com/l/?uddg=https%3A%2F%2Flite.test%2Fx" class='result-link'>Lite hit</a></td></tr>
<tr><td class='result-snippet'> Lite   snippet </td></tr></table>"""

BING = """<ul><li class="b_algo"><h2><a href="{href}">Bing   title</a></h2><p>Bing snippet</p></li><li class="b_ad"></li></ul>"""

STARTPAGE = '<a class="result-title result-link" href="https://sp.test/one"><h2>One</h2></a><a class="result-title" href="/clev?x=1">Ad</a>'

GOOGLE = '<div><a href="/goto?url=ABC"><h3>Title G</h3></a><a href="/other"><h3>skip</h3></a></div>'


def test_ddg_parses_real_url_snippet_and_drops_ads():
    hits = web.parse_ddg(DDG)
    assert [h.url for h in hits] == ["https://example.org/a-post", "https://blog.test/b"]
    assert hits[0].title == "First post"
    assert hits[0].snippet == "A short snippet"


def test_ddg_lite_snippet_comes_from_next_row():
    hits = web.parse_ddg(LITE)
    assert hits[0].url == "https://lite.test/x"
    assert hits[0].snippet == "Lite snippet"


def test_ddg_empty_page_gives_no_hits():
    assert web.parse_ddg("") == []


def test_bing_decodes_wrapped_url():
    real = "https://real.example/post?id=7"
    token = "a1" + base64.urlsafe_b64encode(real.encode()).decode().rstrip("=")
    hits = web.parse_bing(BING.format(href=f"https://www.bing.com/ck/a?!&&p=abc&u={token}&ntb=1"))
    assert [(h.url, h.title, h.snippet) for h in hits] == [(real, "Bing title", "Bing snippet")]


def test_bing_plain_link_is_kept():
    assert web.decode_bing("https://plain.test/x") == "https://plain.test/x"


def test_startpage_keeps_only_real_links():
    assert [h.url for h in web.parse_startpage(STARTPAGE)] == ["https://sp.test/one"]


def test_google_goto_links_collected():
    assert web.parse_google(GOOGLE) == [("/goto?url=ABC", "Title G")]


def test_query_site_filter_and_private_hosts():
    assert web._query("brain fog", "reddit.com") == "brain fog site:reddit.com"
    assert web._query("brain fog", None) == "brain fog"
    assert not web._public("http://127.0.0.1/admin")
    assert not web._public("file:///etc/passwd")
    assert not web._public("http://localhost:8000/")


def test_blocked_detection():
    assert web.blocked(403, "<html></html>")
    assert web.blocked(200, "<title>Just a moment...</title>")
    assert not web.blocked(200, "<html>" + "word " * 6000 + "</html>")


def test_strip_tags_and_lang_meta():
    assert web.strip_tags("<p>Hello <b>there</b></p><p>friend</p>") == "Hello there friend"
    assert web.meta_lang('<!doctype html><html lang="pt-BR"><head>') == "pt-BR"


PAGE = (
    "<html lang='en'><head><title>Brain fog notes</title><meta name='author' content='Ana Test'>"
    "<meta property='og:site_name' content='Test Blog'><meta property='article:published_time' content='2026-11-02'></head>"
    "<body><article><h1>Brain fog notes</h1>"
    + "".join(
        f"<p>Paragraph {i} talks about sleep, memory and the invented fog that some people describe in plain words.</p>"
        for i in range(12)
    )
    + "</article></body></html>"
)


def test_write_article_shapes_the_record(tmp_path):
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    words = web.write_article(w, "https://www.testblog.example/2026/brain-fog", PAGE, "http", comments=0)
    w.close()
    rec = json.loads((tmp_path / "o.jsonl").read_text().splitlines()[0])
    assert words > 100
    assert (rec["platform"], rec["type"], rec["via"]) == ("web", "article", "http")
    assert rec["community"] == "Test Blog"
    assert rec["thread_title"] == "Brain fog notes"
    assert rec["lang"] == "en"
    assert rec["id"] == web.article_id("https://www.testblog.example/2026/brain-fog/")


def test_short_page_is_not_an_article(tmp_path):
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    assert web.write_article(w, "https://x.example/a", "<html><body><p>tiny</p></body></html>", "http", 0) == 0


def test_first_person_rate_tells_accounts_from_reference_text():
    from social_listen.web import first_person_rate

    account = "I started having night sweats at 44 and my doctor told me it was stress. I kept a diary."
    reference = "Perimenopause is the time when the body makes the transition to menopause. Symptoms vary."
    assert first_person_rate(account) > 10
    assert first_person_rate(reference) == 0
    assert first_person_rate("Eu comecei a sentir calorões e minha médica disse que era normal.") > 5


def test_reference_hosts_are_recognized():
    from social_listen.web import is_reference_host

    assert is_reference_host("https://www.mayoclinic.org/diseases-conditions/x")
    assert is_reference_host("https://www.cdc.gov/x") and is_reference_host("https://www.gov.br/saude/x")
    assert not is_reference_host("https://someones-blog.example.com/my-story")


def test_mentions_ignores_accents_and_short_words():
    from social_listen.web import mentions

    assert mentions("Vivendo com calorao todo dia", "menopausa calorão")
    assert not mentions("A blog about games and movies", "menopausa calorão")
