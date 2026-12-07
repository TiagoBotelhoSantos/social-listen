"""Offline tests for the Kwai collector: shaping search rows and video pages, on invented data."""

import json

from social_listen import kwai
from social_listen.common import Writer

ROW = {
    "photo_id": 5200000000000000000,
    "photo_id_str": "5200000000000000123",
    "kwai_id": "some_handle",
    "user_name": "Some Name",
    "caption": "Dicas de sa&uacute;de #menopausa",
    "like_count": 120,
    "view_count": 4500,
    "comment_count": 7,
    "forward_count": 3,
    "timestamp": 1_700_000_000_000,
    "ext_params": {"video": 15000},
    "main_mv_urls": [{"cdn": "x", "url": "https://cdn.example/v.mp4"}],
}


def test_video_url_and_clean():
    assert kwai.video_url(ROW) == "https://www.kwai.com/@some_handle/video/5200000000000000123"
    assert kwai.clean("sa&uacute;de &amp; vida ") == "saúde & vida"


def test_page_transcript_reads_og_description_and_ignores_caption_echo():
    page = '<head><meta data-n-head="ssr" property="og:description" content="texto falado &amp; dito"></head>'
    assert kwai.page_transcript(page) == "texto falado & dito"
    echo = '<meta property="og:description" content="mesma legenda">'
    assert kwai.page_transcript(echo, caption="mesma legenda") == ""
    assert kwai.page_transcript("<html></html>") == ""


def test_video_record_shape(tmp_path):
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    w.write(kwai.video_record(ROW, "fala do video", "guest-api+page", "menopausa"))
    w.close()
    r = json.loads((tmp_path / "o.jsonl").read_text())
    assert (r["platform"], r["type"], r["via"]) == ("kwai", "video", "guest-api+page")
    assert r["text"] == "Dicas de saúde #menopausa"
    assert (r["score"], r["views"], r["replies"]) == (120, 4500, 7)
    assert r["transcript"] == "fala do video" and r["thread_url"] == r["url"]
    assert r["created"].startswith("2023-11-14")
    assert r["extra"]["comments_readable"] is False and r["extra"]["shares"] == 3


def test_search_dedupes_rows_and_stops_when_pages_repeat(monkeypatch):
    pages = {0: [{"photo_id_str": "1"}, {"photo_id_str": "2"}], 50: [{"photo_id_str": "2"}, {"photo_id_str": "3"}]}
    calls = []

    def fake(term, offset, count=50):
        calls.append(offset)
        return pages.get(offset, [{"photo_id_str": "3"}])

    monkeypatch.setattr(kwai, "search_page", fake)
    monkeypatch.setattr(kwai.time, "sleep", lambda s: None)
    rows = kwai.search("x", 100)
    assert [r["photo_id_str"] for r in rows] == ["1", "2", "3"]
    assert len(calls) <= 5  # two pages with nothing new end the loop


def test_pick_video_takes_matching_row_and_transcript():
    state = {
        "data": [
            {
                "photoList": [{"photo_id_str": "9"}, {"photo_id_str": "5"}],
                "seoData": [{"id": "VideoObject", "innerHTML": {"transcript": "algo &amp; mais"}}],
            }
        ]
    }
    row, transcript = kwai.pick_video(state, "5")
    assert row["photo_id_str"] == "5" and transcript == "algo & mais"
    assert kwai.pick_video({}, "5") == (None, "")


def test_video_url_regex():
    assert kwai.VIDEO_URL_RE.search("https://www.kwai.com/@abc.d/video/123?x=1").groups() == ("abc.d", "123")
    assert kwai.VIDEO_URL_RE.search("https://www.kwai.com/discover/x") is None
