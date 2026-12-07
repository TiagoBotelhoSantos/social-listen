"""The CLI wiring: every source's functions take what cmd_source and topic pass them, and options map right."""

import argparse
import importlib
import inspect
from pathlib import Path

import pytest

from social_listen import cli
from social_listen.common import Record, Writer


def _takes(fn, n_positional: int) -> bool:
    params = [p for p in inspect.signature(fn).parameters.values() if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    return len(params) >= n_positional


@pytest.mark.parametrize("name", sorted(cli.SOURCES))
def test_every_source_has_the_functions_the_cli_calls(name):
    module, _help, account_fn, _what = cli.SOURCES[name]
    mod = importlib.import_module(f"social_listen.{module}")
    assert _takes(mod.collect, 4)  # w, query, limit, comments
    assert _takes(mod.collect_urls, 3)  # w, urls, comments
    if account_fn:
        assert _takes(getattr(mod, account_fn), 4)  # w, account, limit, comments


def test_topic_default_names_only_known_sources():
    assert set(cli.TOPIC_DEFAULT.split(",")) <= set(cli.SOURCES) | {"reddit", "tiktok", "instagram"}


def test_call_drops_options_a_function_does_not_take():
    def f(w, q, limit, comments, lang=None):
        return lang

    assert cli._call(f, 1, 2, 3, 4, lang="pt", since="week") == "pt"


def test_call_keeps_options_for_functions_with_kwargs():
    def f(w, q, limit, comments, **options):
        return options

    assert cli._call(f, 1, 2, 3, 4, lang="pt", site=None) == {"lang": "pt"}


def _ns(**kw):
    base = {"cmd": "web", "lang": None, "locale": None, "since": None, "sort": None, "no_whisper": False}
    return argparse.Namespace(**{**base, **kw})


def test_default_locale_implies_no_language_filter():
    assert cli._options(_ns(cmd="topic", locale="en-US"))["lang"] is None


def test_locale_implies_language_and_lang_wins():
    assert cli._options(_ns(cmd="topic", locale="pt-BR"))["lang"] == "pt"
    assert cli._options(_ns(cmd="topic", locale="pt-BR", lang="es"))["lang"] == "es"


def test_since_letters_become_words():
    assert cli._options(_ns(since="w"))["since"] == "week"


def test_reclameaqui_sort_is_its_status():
    opts = cli._options(_ns(cmd="reclameaqui", sort="SOLVED"))
    assert opts["status"] == "SOLVED" and "sort" not in opts


def test_no_whisper_reaches_feeds():
    assert cli._options(_ns(cmd="feeds", no_whisper=True))["transcribe_audio"] is False


def test_every_source_command_parses():
    for name in cli.SOURCES:
        with pytest.raises(SystemExit):  # parses, then refuses to run without a term
            cli.main([name])


def test_writer_hides_names_inside_urls_and_ids(tmp_path: Path):
    w = Writer(tmp_path / "o.jsonl")
    w.write(
        Record(
            "bluesky",
            "post",
            "https://bsky.app/profile/someone.bsky.social/post/3k",
            id="at://did:plc:abc123/app.bsky.feed.post/3k",
            thread_url="https://mastodon.social/users/someone/statuses/1",
            parent_id="https://x.com/someone/status/9",
        )
    )
    w.close()
    line = (tmp_path / "o.jsonl").read_text()
    assert "someone" not in line and "abc123" not in line


def test_writer_removes_contact_data_from_complaints(tmp_path: Path):
    w = Writer(tmp_path / "o.jsonl")
    w.write(Record("reclameaqui", "post", "https://example.com/1", text="cpf 123.456.789-09, (11) 98765-4321, a@b.com"))
    w.write(Record("reddit", "comment", "https://example.com/2", text="write to a@b.com, order 12345678901"))
    w.close()
    text = (tmp_path / "o.jsonl").read_text()
    assert "123.456" not in text and "98765" not in text and "a@b.com" not in text
    assert "12345678901" in text  # outside complaints and reviews only e-mail addresses go


def test_writer_writes_one_date_format(tmp_path: Path):
    from datetime import UTC, datetime

    from social_listen.common import normalize_created

    now = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)
    assert normalize_created("2026-12-07T14:59:31-03:00", now) == "2026-12-07T17:59:31+00:00"
    assert normalize_created("2026-12-07T14:59:31Z", now) == "2026-12-07T14:59:31+00:00"
    assert normalize_created("2026-12-07", now) == "2026-12-07"
    assert normalize_created("November 8, 2026", now).startswith("2026-11-0")
    assert normalize_created("Yesterday 16:33", now).startswith("2026-12-06")
    assert normalize_created("há 2 dias", now).startswith("2026-12-05")
    assert normalize_created("not a date", now) is None


def test_writer_skips_what_the_file_already_has(tmp_path: Path):
    out = tmp_path / "o.jsonl"
    for _ in range(2):
        w = Writer(out)
        w.write(Record("tiktok", "video", "https://example.com/v/1", text="a", id="1"))
        w.write(Record("tiktok", "video", "https://example.com/v/1", text="a", id="1"))
        w.close()
    assert len(out.read_text().splitlines()) == 1
    assert w.duplicates == 2 and "already in the file" in w.summary()


def test_writer_hides_people_named_in_text_but_keeps_the_searched_brand(tmp_path: Path):
    w = Writer(tmp_path / "o.jsonl", keep_names="nubank app")
    w.write(
        Record(
            "x",
            "post",
            "https://example.com/1",
            text="@maria_s1 agreed, and u/joao_p said so too. @nubank please fix. Mail me at a@b.com.",
            extra={"channel": "Maria Channel", "duration": 3},
        )
    )
    w.close()
    line = (tmp_path / "o.jsonl").read_text()
    assert "maria_s1" not in line and "joao_p" not in line and "Maria Channel" not in line
    assert "@nubank" in line and "@anon-" in line and "u/anon-" in line and '"duration": 3' in line


def test_writer_filters_dates_and_excluded_threads_and_logs_the_run(tmp_path: Path):
    import json

    out = tmp_path / "o.jsonl"
    w = Writer(out, query="apple", after="2026-11-01", exclude=["fruit", "pie"], command=["social-listen", "x"], options={})
    w.write(Record("x", "post", "https://e.com/1", text="new phone", id="1", created="2026-11-20T10:00:00+00:00"))
    w.write(Record("x", "post", "https://e.com/2", text="old phone", id="2", created="2026-10-01"))
    w.write(Record("x", "post", "https://e.com/3", text="apple fruit pie", id="3", thread_url="https://e.com/3"))
    w.write(Record("x", "comment", "https://e.com/3#c", text="yum", id="4", thread_url="https://e.com/3"))
    w.write(Record("x", "comment", "https://e.com/1#c", text="undated", id="5"))
    w.write(Record("x", "comment", "https://e.com/1#d", text="three pieces of it", id="6"))  # "pie" is not a word here
    before = w.total()
    w.source_done("x", 0)
    w.close()
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert [r["id"] for r in rows] == ["1", "5", "6"] and before == 3
    assert rows[0]["query"] == "apple" and rows[0]["run"]
    run = json.loads((tmp_path / "o.runs.json").read_text())[-1]
    assert run["left_out"] == {"outside the dates": 1, "excluded word": 2} and run["undated_kept"] == 2
    assert run["sources"] == [{"source": "x", "records": 3}] and run["command"] == ["social-listen", "x"]


def test_export_writes_one_csv_row_per_record(tmp_path: Path):
    import csv

    out = tmp_path / "o.jsonl"
    w = Writer(out, keep_authors=True)
    w.write(Record("x", "post", "https://e.com/1", text='olá, "mundo"\nsegunda linha', id="1", extra={"a": 1}))
    w.write(Record("x", "video", "https://e.com/2", transcript="x" * 40000, id="2"))
    w.close()
    assert cli.export_csv(out, tmp_path / "o.csv") == 2
    rows = list(csv.DictReader((tmp_path / "o.csv").open(encoding="utf-8-sig")))
    assert rows[0]["text"] == 'olá, "mundo"\nsegunda linha' and rows[0]["extra"] == '{"a": 1}'
    assert len(rows[1]["transcript"]) < 32767


def test_after_reaches_search_engines_as_their_nearest_window():
    from datetime import date, timedelta

    a = _ns(cmd="web", after=(date.today() - timedelta(days=5)).isoformat())
    assert cli._options(a)["since"] == "week"


def test_writer_fills_a_missing_language_only_when_sure(tmp_path: Path):
    import json

    w = Writer(tmp_path / "o.jsonl")
    w.write(
        Record("reddit", "comment", "https://e.com/1", text="Eu sinto muito calor à noite e não consigo dormir direito.", id="1")
    )
    w.write(Record("reddit", "comment", "https://e.com/2", text="ok", id="2"))
    w.write(Record("news", "article", "https://e.com/3", text="Some English text here about sleep.", id="3", lang="pt-BR"))
    w.close()
    rows = [json.loads(x) for x in (tmp_path / "o.jsonl").read_text().splitlines()]
    assert rows[0]["lang"] == "pt" and rows[0]["extra"]["lang_detected"] is True
    assert rows[1]["lang"] is None
    assert rows[2]["lang"] == "pt" and "lang_detected" not in rows[2]["extra"]  # the source's word wins
