from social_listen import mastodon
from social_listen.common import Writer


def status(sid, content="<p>Ola <a href='x'>#menopausa</a></p><p>segunda linha &amp; mais</p>", **kw):
    s = {
        "id": sid,
        "uri": f"https://a.example/users/ana/statuses/{sid}",
        "url": f"https://a.example/@ana/{sid}",
        "created_at": "2026-02-03T04:05:06.000Z",
        "language": "pt",
        "content": content,
        "replies_count": 0,
        "reblogs_count": 3,
        "favourites_count": 7,
        "account": {"acct": "ana@a.example"},
        "tags": [{"name": "menopausa"}],
        "reblog": None,
        "in_reply_to_id": None,
    }
    s.update(kw)
    return s


def test_to_text_strips_html_and_keeps_paragraphs():
    assert mastodon.to_text("<p>a<br>b</p><p>c &amp; d</p>") == "a\nb\n\nc & d"


def test_hashtags_from_query():
    assert mastodon.hashtags("Perimenopausa Sintomas") == ["perimenopausasintomas", "perimenopausa", "sintomas"]
    assert mastodon.hashtags("menopausa") == ["menopausa"]
    assert mastodon.hashtags("#Saúde da mulher")[1] == "saude"


def test_shape():
    r = mastodon.shape(status("1"), instance="a.example")
    assert r.platform == "mastodon" and r.text.startswith("Ola #menopausa\n\nsegunda")
    assert (r.score, r.lang, r.author, r.community) == (7, "pt", "ana@a.example", "a.example")
    assert r.extra["reblogs"] == 3 and r.extra["tags"] == ["menopausa"]


def test_collect_dedupes_across_instances_and_reads_replies(monkeypatch, tmp_path):
    parent = status("1", replies_count=1)
    reply = status("2", "<p>resposta</p>", in_reply_to_id="1")

    def fake(url, tries=3):
        if "/context" in url:
            return {"ancestors": [], "descendants": [reply]}
        if "max_id" in url:
            return []
        return [parent, status("9", reblog={"id": "x"})]

    monkeypatch.setattr(mastodon, "get_json", fake)
    monkeypatch.setattr(mastodon, "PAGE_PAUSE", 0)
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    mastodon.collect(w, "menopausa", limit=10, instances=["a.example", "b.example"])
    assert w.counts == {"mastodon/post": 1, "mastodon/comment": 1}


def test_collect_urls_rejects_foreign_url(tmp_path):
    w = Writer(tmp_path / "o.jsonl")
    mastodon.collect_urls(w, ["https://example.com/page"])
    assert w.counts == {}
