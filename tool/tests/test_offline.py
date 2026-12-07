"""Offline tests: parsing and record shaping. Live platform checks are manual (see CONTRIBUTING.md)."""

import json

from social_listen import cli, common, instagram, reddit, tiktok
from social_listen.common import Record, Writer, iso, slug


def test_vtt_to_text_drops_timing_and_duplicates():
    vtt = (
        "WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.000\nninguém avisa\n\n2\n00:00:02.000 --> 00:00:04.000\nninguém avisa\no calor\n"
    )
    assert tiktok.vtt_to_text(vtt) == "ninguém avisa o calor"


def test_instagram_description_tag_parses():
    desc = '18K likes, 311 comments - natgeo on October 20, 2026: "Some of the best reasons to travel.\n\nPhoto by X".'
    m = instagram.OG_RE.match(desc)
    assert m
    assert instagram._count(m.group(1)) == 18_000
    assert instagram._count(m.group(2)) == 311
    assert m.group(3) == "natgeo"
    assert m.group(5).startswith("Some of the best")


def test_count_handles_suffixes_and_commas():
    assert instagram._count("1,234") == 1234
    assert instagram._count("2.5M") == 2_500_000
    assert instagram._count(None) is None


def test_reddit_post_id_and_tree_walk():
    assert reddit.post_id("/r/30mais/comments/1y6qi42/titulo/") == "1y6qi42"
    tree = [
        {
            "kind": "t1",
            "data": {
                "id": "a",
                "body": "x",
                "replies": {
                    "data": {
                        "children": [
                            {"kind": "t1", "data": {"id": "b", "body": "y", "replies": ""}},
                            {"kind": "more", "data": {"children": ["c"]}},
                        ]
                    }
                },
            },
        }
    ]
    out = []
    reddit._walk(tree, out)
    assert [c["id"] for c in out] == ["a", "b"]


def test_writer_pseudonymizes_authors_and_url_handles(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "HOME", tmp_path / "home")
    w = Writer(tmp_path / "o.jsonl")
    w.write(
        Record(
            "tiktok",
            "comment",
            "https://www.tiktok.com/@someone/video/1?comment=2",
            author="someone",
            thread_url="https://www.tiktok.com/@someone/video/1",
        )
    )
    w.write(Record("reddit", "comment", "https://x/1", author="[deleted]"))
    w.write(Record("reddit", "comment", "https://x/2", author="AutoModerator"))
    w.close()
    rows = [json.loads(l) for l in (tmp_path / "o.jsonl").read_text().splitlines()]
    assert rows[0]["author"].startswith("anon-") and "someone" not in json.dumps(rows[0])
    assert rows[0]["url"].startswith("https://www.tiktok.com/@anon-") and rows[0]["url"].endswith("/video/1?comment=2")
    assert rows[1]["author"] is None and rows[2]["author"] == "AutoModerator"
    # the salt makes the hash differ from a plain hash of the name
    import hashlib

    assert rows[0]["author"] != "anon-" + hashlib.sha256(b"someone").hexdigest()[:10]
    assert (tmp_path / "home" / "salt").exists()


def test_writer_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "HOME", tmp_path / "home")
    w = Writer(tmp_path / "o.jsonl")
    w.write(Record("reddit", "comment", "https://x", text="oi", author="someone"))
    w.close()
    row = json.loads((tmp_path / "o.jsonl").read_text())
    assert row["author"].startswith("anon-") and "someone" not in row["author"]
    assert row["platform"] == "reddit" and row["collected_at"]
    assert "1 records" in w.summary()


def test_writer_keeps_authors_when_asked(tmp_path):
    w = Writer(tmp_path / "o.jsonl", keep_authors=True)
    w.write(Record("tiktok", "video", "https://x", author="someone"))
    w.close()
    assert json.loads((tmp_path / "o.jsonl").read_text())["author"] == "someone"


def test_iso_and_slug():
    assert iso(0) == "1970-01-01T00:00:00+00:00"
    assert iso(None) is None
    assert slug("Calorão & Menopausa!") == "calor-o-menopausa"


def test_cli_parses_every_command():
    commands = (
        ["topic", "x"],
        ["reddit", "x"],
        ["reddit-archive", "sub"],
        ["reddit-thread", "https://www.reddit.com/r/a/comments/b/"],
        ["tiktok", "x", "--tag"],
        ["instagram", "natgeo"],
        ["read", "https://example.com"],
        ["doctor"],
    )
    for argv in commands:
        try:
            cli.main(argv + ["--help"])
        except SystemExit as e:
            assert e.code == 0, argv


def test_writer_creates_no_file_without_records(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "HOME", tmp_path / "home")
    Writer(tmp_path / "none.jsonl").close()
    assert not (tmp_path / "none.jsonl").exists()


def test_window_days_must_be_positive():
    import pytest

    with pytest.raises(SystemExit):
        cli.main(["reddit-archive", "sub", "--window-days", "0"])


def test_read_refuses_local_addresses():
    import pytest

    from social_listen.read import read

    for url in (
        "file:///etc/passwd",
        "http://localhost:8080/",
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[fd00::1]/",
        "http://[fe80::1]/",
        "http://10.0.0.1/",
        "http://no-such-host.invalid/",
    ):
        with pytest.raises(SystemExit):
            read(url)


def test_reddit_thread_rejects_non_thread_urls(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "HOME", tmp_path / "home")
    w = Writer(tmp_path / "o.jsonl")
    assert reddit.write_thread(w, "/https://redd.it/abc") is None
