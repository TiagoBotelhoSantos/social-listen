"""Offline tests for stackexchange.py: one fake site with a question, an answer and two comments."""

import json

from social_listen import stackexchange as se
from social_listen.common import Writer

Q = {
    "question_id": 1,
    "link": "https://health.example/q/1",
    "title": "Invented?",
    "body": "<p>Q body</p>",
    "score": 5,
    "answer_count": 1,
    "view_count": 99,
    "tags": ["t"],
    "creation_date": 1_700_000_000,
    "owner": {"display_name": "asker"},
    "is_answered": True,
}
A = {
    "answer_id": 2,
    "question_id": 1,
    "body": "<p>A body</p>",
    "score": 3,
    "is_accepted": True,
    "creation_date": 1_700_000_100,
    "owner": {"display_name": "helper"},
}
C1 = {"comment_id": 3, "post_id": 1, "body": "c on q", "score": 0, "creation_date": 1_700_000_200, "owner": {"display_name": "x"}}
C2 = {"comment_id": 4, "post_id": 2, "body": "c on a", "score": 1, "creation_date": 1_700_000_300, "owner": {"display_name": "y"}}


def fake_api(path, params, tries=3):
    if path == "search/advanced":
        return {"items": [Q]}
    if path.endswith("/answers"):
        return {"items": [A], "has_more": False}
    return {"items": [C1, C2], "has_more": False}


def test_collect_site_writes_question_answer_and_comments(monkeypatch, tmp_path):
    monkeypatch.setattr(se, "api", fake_api)
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    assert se.collect_site(w, "q", "health", 5, 10) == 3
    w.close()
    rows = [json.loads(x) for x in (tmp_path / "o.jsonl").read_text().splitlines()]
    assert [r["id"] for r in rows] == ["health:q1", "health:a2", "health:c3", "health:c4"]
    assert rows[0]["type"] == "post" and rows[0]["score"] == 5 and rows[0]["views"] == 99 and rows[0]["community"] == "health"
    assert rows[1]["parent_id"] == "health:q1" and rows[1]["extra"]["accepted"] is True and rows[1]["text"] == "A body"
    assert rows[3]["parent_id"] == "health:a2"


def test_comments_cap_limits_replies_per_question(monkeypatch, tmp_path):
    monkeypatch.setattr(se, "api", fake_api)
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    assert se.collect_site(w, "q", "health", 5, 2) == 2
    w.close()


def test_batches_join_ids_with_semicolons():
    assert list(se.batches(list(range(1, 6)), 2)) == ["1;2", "3;4", "5"]
