"""Offline tests for reclameaqui.py with invented complaint payloads."""

import json

from social_listen import reclameaqui as ra
from social_listen.common import Writer

DETAIL = {
    "id": "AAAAAAAAAAAAAAAA",
    "title": "Cobrança errada",
    "description": "Fui cobrado<br/>duas vezes",
    "created": "2026-12-01T10:00:00",
    "url": "cobranca-errada_AAAAAAAAAAAAAAAA",
    "status": "ANSWERED",
    "solved": True,
    "evaluated": True,
    "userCity": "Rio",
    "userState": "RJ",
    "companyId": "9",
    "companyShortname": "acme",
    "companyName": "Acme",
    "category": {"name": "Bancos"},
    "problemType": {"name": "Cobrança"},
    "productType": {"name": "Conta"},
    "interactions": [
        {"id": "i1", "type": "ANSWER", "message": "Olá,<br/>resolvido", "created": "2026-12-02T10:00:00"},
        {"id": "i2", "type": "REPLY", "message": "obrigado", "created": "2026-12-02T11:00:00"},
        {"id": "i3", "type": "FINAL_ANSWER", "message": "9", "created": "2026-12-02T12:00:00"},
    ],
}


def test_complaint_records_split_post_company_reply_and_grade():
    recs = ra.complaint_records(DETAIL)
    assert [r.type for r in recs] == ["post", "comment", "comment"]
    post = recs[0]
    assert post.platform == "reclameaqui" and post.score == 9 and post.community == "Acme" and post.replies == 2
    assert post.text == "Cobrança errada\n\nFui cobrado\nduas vezes"
    assert post.url == "https://www.reclameaqui.com.br/acme/cobranca-errada_AAAAAAAAAAAAAAAA/"
    assert recs[1].extra["kind"] == "company-reply" and recs[1].parent_id == "AAAAAAAAAAAAAAAA"
    assert recs[2].extra["kind"] == "consumer-reply"


def test_resolve_company_prefers_exact_shortname(monkeypatch):
    monkeypatch.setattr(
        ra, "search_company", lambda q, n=5: [{"shortname": "acme-park", "id": "2"}, {"shortname": "acme", "id": "1"}]
    )
    assert ra.resolve_company("https://www.reclameaqui.com.br/empresa/acme/")["id"] == "1"
    assert ra.resolve_company("acme zzz")["id"] == "2"


def test_collect_pages_and_writes(monkeypatch, tmp_path):
    monkeypatch.setattr(ra, "search_company", lambda q, n=5: [{"shortname": "acme", "id": "9", "companyName": "Acme"}])
    monkeypatch.setattr(
        ra, "complaints_page", lambda cid, status, page: ([{"id": "AAAAAAAAAAAAAAAA"}, {"id": "BBBBBBBBBBBBBBBB"}], 1)
    )
    monkeypatch.setattr(ra, "complaint_detail", lambda cid: DETAIL)
    monkeypatch.setattr(ra.time, "sleep", lambda s: None)
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    ra.collect(w, "acme", limit=1)
    w.close()
    rows = [json.loads(x) for x in (tmp_path / "o.jsonl").read_text().splitlines()]
    assert [r["type"] for r in rows] == ["post", "comment", "comment"]
