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
