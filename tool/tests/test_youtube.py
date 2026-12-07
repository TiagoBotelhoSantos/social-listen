"""Offline tests for the YouTube collector: parsing and record shaping on invented data."""

import json

from social_listen import youtube
from social_listen.common import Writer

INFO = {
    "id": "abcdefghijk",
    "title": "Invented title",
    "description": "Invented description",
    "uploader_id": "@someone",
    "channel": "Some Channel",
    "timestamp": 1_700_000_000,
    "like_count": 12,
    "comment_count": 3,
    "view_count": 999,
    "duration": 45,
    "language": "pt-BR",
    "comments": [
        {"id": "c1", "parent": "root", "text": "top level", "like_count": 5, "author": "@ana", "timestamp": 1_700_000_100},
        {"id": "c1.r1", "parent": "c1", "text": "a reply", "like_count": 1, "author": "@bia", "timestamp": 1_700_000_200},
    ],
    "subtitles": {"en": [{"ext": "json3", "url": "http://x/en"}]},
    "automatic_captions": {
        "pt": [{"ext": "json3", "url": "http://x/pt"}],
        "pt-orig": [{"ext": "json3", "url": "http://x/pt-orig"}],
        "de": [{"ext": "json3", "url": "http://x/de"}],
    },
}


def test_video_id_from_urls():
    assert youtube.video_id("https://www.youtube.com/watch?v=abcdefghijk&t=3") == "abcdefghijk"
    assert youtube.video_id("https://youtu.be/abcdefghijk") == "abcdefghijk"
    assert youtube.video_id("https://www.youtube.com/shorts/abcdefghijk") == "abcdefghijk"
    assert youtube.video_id("abcdefghijk") == "abcdefghijk"
    assert youtube.video_id("nonsense") is None


def test_flat_urls_dedupes_and_skips_non_videos():
    out = "\n".join(
        [
            json.dumps({"id": "abcdefghijk"}),
            json.dumps({"id": "abcdefghijk"}),
            json.dumps({"id": "UCsomechannelid_not11"}),
            "not json",
        ]
    )
    assert youtube.flat_urls(out) == ["https://www.youtube.com/watch?v=abcdefghijk"]


def test_parse_json3_joins_words_and_drops_empty_events():
    raw = json.dumps(
        {
            "events": [
                {"tStartMs": 0},
                {"segs": [{"utf8": "o"}, {"utf8": " calor"}]},
                {"segs": [{"utf8": "\n"}]},
                {"segs": [{"utf8": "passa"}]},
            ]
        }
    )
    assert youtube.parse_json3(raw) == "o calor passa"


def test_pick_track_prefers_manual_then_original_automatic():
    kind, f = youtube.pick_track(INFO)
    assert (kind, f["url"]) == ("manual", "http://x/en")  # any manual track beats automatic
    no_manual = {**INFO, "subtitles": {}}
    kind, f = youtube.pick_track(no_manual)
    assert (kind, f["url"]) == ("auto", "http://x/pt-orig")  # the spoken language, not a machine translation
    assert youtube.pick_track({"language": "en"}) is None


def test_pick_track_manual_in_video_language_wins_over_other_manual():
    info = {
        "language": "pt",
        "subtitles": {"en": [{"ext": "json3", "url": "http://x/en"}], "pt-BR": [{"ext": "json3", "url": "http://x/ptbr"}]},
    }
    assert youtube.pick_track(info)[1]["url"] == "http://x/ptbr"


def test_comment_args_caps_and_sorts_by_top():
    assert youtube.comment_args(0, 3) == []
    args = youtube.comment_args(100, 3)
    assert args[0] == "--write-comments"
    assert args[2] == "youtube:max_comments=100,all,100,3;comment_sort=top"
    assert "max_comments=50,all,0,0" in youtube.comment_args(50, 0)[2]


def test_records_shape(tmp_path):
    url = "https://www.youtube.com/watch?v=abcdefghijk"
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    w.write(youtube.video_record(INFO, url, "spoken words", "yt-dlp+captions-auto", "menopausa"))
    for r in youtube.comment_records(INFO, url, INFO["title"], "menopausa"):
        w.write(r)
    w.close()
    video, top, reply = (json.loads(line) for line in (tmp_path / "o.jsonl").read_text().splitlines())
    assert video["platform"] == "youtube" and video["type"] == "video"
    assert (video["score"], video["replies"], video["views"], video["transcript"]) == (12, 3, 999, "spoken words")
    assert video["extra"]["is_short"] is True and video["author"] == "someone"
    assert top["type"] == "comment" and top["parent_id"] == "abcdefghijk" and top["thread_url"] == url
    assert reply["parent_id"] == "c1" and reply["thread_title"] == "Invented title" and reply["author"] == "bia"
    assert top["via"] == "yt-dlp" and top["created"].startswith("2023-11-14")


def test_is_short():
    assert youtube.is_short({"duration": 59})
    assert youtube.is_short({"duration": 120, "title": "x #Shorts"})
    assert not youtube.is_short({"duration": 120, "title": "x"})
