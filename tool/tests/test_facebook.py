import json

from social_listen import facebook as fb


def _story(post_id, text, url, comments):
    nodes = [
        {
            "__typename": "Comment",
            "id": f"c{post_id}{i}",
            "legacy_fbid": f"9{post_id}{i}",
            "depth": 0,
            "created_time": 1700000050 + i,
            "body": {"text": body},
            "author": {"name": name},
            "feedback": {"reaction_count": 2 + i},
        }
        for i, (name, body) in enumerate(comments)
    ]
    return {
        "__typename": "Story",
        "post_id": post_id,
        "creation_time": 1700000000,
        "permalink_url": url,
        "actors": [{"name": "Some Page"}],
        "comet_sections": {
            "content": {"story": {"message": {"text": text}}},
            "feedback": {"comment_rendering_instance": {"comments": {"total_count": 40, "edges": [{"node": n} for n in nodes]}}},
            "summary": {
                "comet_ufi_summary_and_actions_renderer": {
                    "feedback": {"reaction_count": {"count": 120}, "share_count": {"count": 7}}
                }
            },
        },
    }


HTML = (
    '<script type="application/json" data-sjs>'
    + json.dumps(
        {
            "data": {
                "a": _story(
                    "10",
                    "First invented post",
                    "https://www.facebook.com/somepage/posts/pfbidAAA",
                    [("Ana", "nice"), ("Bo", "agree")],
                ),
                "b": _story("11", "Second invented post", "https://www.facebook.com/somepage/posts/pfbidBBB", [("Cy", "hello")]),
            }
        }
    )
    + "</script>"
)


def test_parse_page_attaches_comments_to_their_post():
    posts = fb.parse_page(HTML)
    assert [p["id"] for p in posts] == ["10", "11"]
    assert [c["text"] for c in posts[0]["comments"]] == ["nice", "agree"]
    assert [c["text"] for c in posts[1]["comments"]] == ["hello"]


def test_parse_page_post_numbers_come_from_the_post_not_a_comment():
    p = fb.parse_page(HTML)[0]
    assert p["reactions"] == 120 and p["shares"] == 7 and p["comments_total"] == 40
    assert p["text"] == "First invented post" and p["author"] == "Some Page"


def test_normalize_strips_tracking_and_mobile_hosts():
    assert fb.normalize("https://m.facebook.com/page/posts/pfbidX?mibextid=abc") == "https://www.facebook.com/page/posts/pfbidX"
    assert fb.normalize("https://www.facebook.com/permalink.php?story_fbid=1&id=2").endswith("story_fbid=1&id=2")


def test_is_post_url():
    assert fb.is_post_url("https://www.facebook.com/p/posts/pfbidX")
    assert not fb.is_post_url("https://www.facebook.com/natgeo")
