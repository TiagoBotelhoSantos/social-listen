"""Offline tests for hackernews.py with invented Algolia payloads."""

import json

from social_listen import hackernews

STORY = {
    "id": 11,
    "type": "story",
    "title": "Ask: invented?",
    "text": "<p>Body &amp; more</p>",
    "author": "pg",
    "points": 42,
    "created_at_i": 1_700_000_000,
    "url": None,
    "children": [
        {
            "id": 12,
            "type": "comment",
            "text": "<p>top</p>",
            "author": "a",
            "parent_id": 11,
            "created_at_i": 1_700_000_100,
            "children": [
                {
                    "id": 13,
                    "type": "comment",
                    "text": "nested",
                    "author": "b",
                    "parent_id": 12,
                    "created_at_i": 1_700_000_200,
                    "children": [],
                }
            ],
        },
        {"id": 14, "type": "comment", "text": None, "author": None, "parent_id": 11, "children": []},
    ],
}


def test_flatten_is_depth_first_and_keeps_deleted():
    ids = [c["id"] for c in hackernews.flatten(STORY, [])]
    assert ids == [12, 13, 14]


def test_story_and_comment_records():
    comments = hackernews.flatten(STORY, [])
    s = hackernews.story_record(STORY, len(comments))
    assert s.platform == "hackernews" and s.type == "post" and s.score == 42 and s.replies == 3
    assert s.text == "Ask: invented?\n\nBody & more" and s.url.endswith("item?id=11")
    c = hackernews.comment_record(comments[1], STORY)
    assert c.parent_id == "12" and c.score is None and c.text == "nested" and c.thread_title == "Ask: invented?"
    assert hackernews.comment_record(comments[2], STORY) is None


def test_story_id_from_urls():
    assert hackernews.story_id("https://news.ycombinator.com/item?id=123") == "123"
    assert hackernews.story_id("https://hn.algolia.com/items/55") == "55"
    assert hackernews.story_id("https://example.com") is None


def test_write_story_caps_comments(monkeypatch, tmp_path):
    from social_listen.common import Writer

    monkeypatch.setattr(hackernews, "api", lambda path, params=None, tries=3: STORY)
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    assert hackernews.write_story(w, 11, 1) == 1
    w.close()
    rows = [json.loads(x) for x in (tmp_path / "o.jsonl").read_text().splitlines()]
    assert [r["type"] for r in rows] == ["post", "comment"]
