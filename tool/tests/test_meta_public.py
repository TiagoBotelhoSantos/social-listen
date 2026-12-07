import base64

from social_listen import meta_public as m


def test_instagram_post_url_normalizes_forms():
    assert (
        m.instagram_post_url("https://www.instagram.com/someone/p/AbC123xyz_/?hl=en") == "https://www.instagram.com/p/AbC123xyz_/"
    )
    assert m.instagram_post_url("instagram.com/reels/XyZ987abc") == "https://www.instagram.com/reel/XyZ987abc/"
    assert m.instagram_post_url("https://www.instagram.com/someone/") is None


def test_shortcode():
    assert m.shortcode("https://www.instagram.com/p/AbC-123_x/") == "AbC-123_x"
    assert m.shortcode("https://www.instagram.com/reel/Zz9/") == "Zz9"
    assert m.shortcode("https://example.com/") is None


def test_parse_ig_comments_shapes_and_cursor():
    payload = {
        "data": {
            "xig_polaris_media": {
                "comments_connection": {
                    "edges": [
                        {
                            "node": {
                                "pk": "111",
                                "id": "111",
                                "text": "first",
                                "created_at": 1700000000,
                                "comment_like_count": 3,
                                "child_comment_count": 2,
                                "parent_comment_id": None,
                                "user": {"username": "ana"},
                            }
                        },
                        {"node": {"pk": "112", "text": "second", "created_at": 1700000100, "user": {"username": "bo"}}},
                    ],
                    "page_info": {"end_cursor": "CUR", "has_next_page": True},
                }
            }
        }
    }
    comments, nxt = m.parse_ig_comments(payload)
    assert [c["id"] for c in comments] == ["111", "112"]
    assert comments[0]["likes"] == 3 and comments[0]["replies"] == 2 and comments[0]["author"] == "ana"
    assert nxt == "CUR"


def test_parse_ig_comments_last_page_and_errors():
    last = {
        "data": {
            "xig_polaris_media": {"comments_connection": {"edges": [], "page_info": {"end_cursor": None, "has_next_page": False}}}
        }
    }
    assert m.parse_ig_comments(last) == ([], None)
    try:
        m.parse_ig_comments({"errors": [{"message": "Rate limit exceeded"}]})
    except RuntimeError as exc:
        assert "Rate limit" in str(exc)
    else:
        raise AssertionError("an error answer must raise")


def test_bing_targets_decodes_hidden_urls():
    target = "https://www.instagram.com/p/AbC123xyz_/"
    enc = base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
    text = f'<a href="https://www.bing.com/ck/a?!&&p=x&u=a1{enc}&ntb=1">'
    assert target in m._bing_targets(text)


def test_data_sjs_filters_and_skips_bad_json():
    html = (
        '<script type="application/json" nonce="a" data-sjs>{"keep": 1, "taken_at": 2}</script>'
        '<script type="application/json" data-sjs>{broken</script>'
        '<script type="application/json" data-sjs>{"other": 1}</script>'
    )
    assert list(m.data_sjs(html, "taken_at")) == [{"keep": 1, "taken_at": 2}]
    assert len(list(m.data_sjs(html))) == 2


def test_walk_visits_nested_dicts():
    seen = [d.get("n") for d in m.walk({"n": 1, "a": [{"n": 2}, {"b": {"n": 3}}]})]
    assert sorted(x for x in seen if x) == [1, 2, 3]
