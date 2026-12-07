from social_listen import lemmy
from social_listen.common import Writer


def post_view(pid=1, comments=2):
    return {
        "post": {
            "id": pid,
            "ap_id": f"https://a.example/post/{pid}",
            "name": "Titulo",
            "body": "corpo",
            "url": "https://x.example/l",
            "published": "2026-03-04T05:06:07.000000Z",
            "language_id": 37,
            "deleted": False,
            "removed": False,
        },
        "creator": {"name": "ana"},
        "community": {"name": "saude", "actor_id": "https://b.example/c/saude"},
        "counts": {"score": 9, "comments": comments, "upvotes": 10, "downvotes": 1},
    }


def comment_view(cid, path):
    return {
        "comment": {
            "id": cid,
            "ap_id": f"https://a.example/comment/{cid}",
            "content": "resp",
            "path": path,
            "published": "2026-03-04T06:00:00.000000Z",
            "deleted": False,
            "removed": False,
        },
        "creator": {"name": "bo"},
        "counts": {"score": 2, "child_count": 1},
    }


def test_shape_post():
    r = lemmy.shape_post(post_view(), "a.example")
    assert r.type == "post" and r.thread_title == "Titulo" and r.score == 9 and r.replies == 2
    assert r.text == "corpo\n\nLink: https://x.example/l"
    assert r.community == "saude@b.example" and r.extra["downvotes"] == 1


def test_shape_comment_parent_from_path():
    top = lemmy.shape_comment(comment_view(10, "0.10"), post_view(), "a.example")
    child = lemmy.shape_comment(comment_view(11, "0.10.11"), post_view(), "a.example")
    assert top.parent_id is None and child.parent_id == "10"
    assert child.thread_url == "https://a.example/post/1"


def test_collect_dedupes_instances_and_reads_comments(monkeypatch, tmp_path):
    def fake(instance, path, params, tries=4):
        if path == "search":
            return {"posts": [post_view(1)]}
        return {"comments": [comment_view(10, "0.10"), comment_view(11, "0.10.11")]}

    monkeypatch.setattr(lemmy, "api", fake)
    monkeypatch.setattr(lemmy, "PAGE_PAUSE", 0)
    w = Writer(tmp_path / "o.jsonl")
    lemmy.collect(w, "q", limit=10, instances=["a.example", "b.example"])
    assert w.counts == {"lemmy/post": 1, "lemmy/comment": 2}


def test_collect_urls_rejects_foreign_url(tmp_path):
    w = Writer(tmp_path / "o.jsonl")
    lemmy.collect_urls(w, ["https://example.com/x"])
    assert w.counts == {}
