import json

from social_listen import threads as t


def _post(pk, code, user, text, reply_to=None, replies=0):
    return {
        "pk": pk,
        "code": code,
        "user": {"username": user},
        "taken_at": 1700000000,
        "like_count": 4,
        "caption": {"text": text},
        "detected_language": "en",
        "text_post_app_info": {
            "is_reply": bool(reply_to),
            "reply_to_post_id": reply_to,
            "direct_reply_count": replies,
            "repost_count": 1,
        },
    }


def _html(*posts):
    blob = {"require": [[{"__bbox": {"result": {"data": {"edges": [{"node": p} for p in posts]}}}}]]}
    return f'<script type="application/json" data-sjs>{json.dumps(blob)}</script>'


HTML = _html(
    _post("1", "AAA", "alice", "Main post about sleep", replies=2),
    _post("2", "BBB", "bob", "reply one", reply_to="1"),
    _post("3", "CCC", "carol", "reply two", reply_to="1"),
    _post("4", "DDD", "dave", "an unrelated recommendation"),
    _post("2", "BBB", "bob", "reply one"),  # same post twice: kept once
)


def test_parse_posts_dedupes_and_shapes():
    posts = t.parse_posts(HTML)
    assert [p["id"] for p in posts] == ["1", "2", "3", "4"]
    assert posts[0]["url"] == "https://www.threads.com/@alice/post/AAA"
    assert posts[0]["replies"] == 2 and posts[0]["lang"] == "en" and posts[1]["reply_to"] == "1"


def test_split_thread_keeps_only_replies():
    main, replies = t.split_thread(t.parse_posts(HTML), "AAA")
    assert main["author"] == "alice"
    assert [r["author"] for r in replies] == ["bob", "carol"]


def test_split_thread_missing_post():
    assert t.split_thread(t.parse_posts(HTML), "ZZZ") == (None, [])


def test_on_topic_ignores_case_and_accents():
    assert t.on_topic("Menopáusia e sono", "menopausia")
    assert t.on_topic("Life after MENOPAUSE", "menopause symptoms")
    assert not t.on_topic("Cooking pasta tonight", "menopause")


def test_record_marks_replies_as_comments():
    main, replies = t.split_thread(t.parse_posts(HTML), "AAA")
    rec = t._record(replies[0], "comment", None, main)
    assert rec.type == "comment" and rec.parent_id == "1" and rec.thread_url == main["url"] and rec.platform == "threads"
