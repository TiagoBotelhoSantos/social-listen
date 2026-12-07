"""Offline tests for reviews.py: Play, App Store and Trustpilot shaping from invented payloads."""

import json
from datetime import datetime

from social_listen import reviews

APP = {"appId": "com.example.app", "title": "Example"}


def test_play_review_with_developer_reply():
    r = {
        "reviewId": "gp:1",
        "userName": "ann",
        "content": "slow",
        "score": 2,
        "thumbsUpCount": 9,
        "appVersion": "1.2",
        "at": datetime(2026, 1, 2, 3, 4),
        "replyContent": "sorry",
        "repliedAt": datetime(2026, 1, 3),
    }
    rev, reply = reviews.play_review_records(APP, r)
    assert rev.platform == "googleplay" and rev.type == "review" and rev.score == 2 and rev.extra["helpful"] == 9
    assert rev.created.startswith("2026-01-02T03:04") and rev.community == "com.example.app"
    assert reply.type == "comment" and reply.parent_id == "gp:1" and reply.text == "sorry"


def test_play_review_without_reply_is_one_record():
    r = {"reviewId": "gp:2", "userName": "b", "content": "ok", "score": 5, "thumbsUpCount": 0, "at": None, "replyContent": None}
    assert len(reviews.play_review_records(APP, r)) == 1


def test_appstore_entry_and_app_entry():
    entry = {
        "author": {"name": {"label": "carl"}},
        "updated": {"label": "2026-06-25T16:09:10-07:00"},
        "im:rating": {"label": "1"},
        "im:version": {"label": "3.0"},
        "id": {"label": "777"},
        "title": {"label": "Bad"},
        "content": {"label": "Crashes"},
        "im:voteSum": {"label": "2"},
        "im:voteCount": {"label": "3"},
    }
    rec = reviews.appstore_record({"appId": "42", "title": "Example"}, entry, "br")
    assert rec.platform == "appstore" and rec.score == 1 and rec.text == "Bad\n\nCrashes" and rec.extra["votes"] == 3
    assert rec.author == "carl" and rec.community == "Example"
    assert reviews.appstore_record({"appId": "42"}, {"id": {"label": "42"}, "im:name": {"label": "Example"}}, "br") is None


def test_trustpilot_domain_and_next_data():
    assert reviews.trustpilot_domain("https://www.trustpilot.com/review/example.com?page=2") == "example.com"
    assert reviews.trustpilot_domain("https://example.com/path") == "example.com"
    html = '<script id="__NEXT_DATA__" type="application/json">{"props": {"pageProps": {"reviews": []}}}</script>'
    assert reviews.next_data(html)["props"]["pageProps"] == {"reviews": []}
    assert reviews.next_data("<html></html>") is None


def test_trustpilot_records_with_company_reply():
    props = {
        "businessUnit": {"displayName": "Example Co"},
        "reviews": [
            {
                "id": "abc",
                "title": "Late",
                "text": "Never arrived",
                "rating": 1,
                "likes": 4,
                "language": "en",
                "dates": {"publishedDate": "2026-05-01T10:00:00.000Z", "experiencedDate": "2026-04-20"},
                "consumer": {"displayName": "dee", "countryCode": "US"},
                "reply": {"message": "We are sorry", "publishedDate": "2026-05-02"},
            },
            {"id": "def", "title": "", "text": "Fine", "rating": 4, "dates": {}, "consumer": {}},
        ],
    }
    recs = reviews.trustpilot_records("example.com", props)
    assert [r.type for r in recs] == ["review", "comment", "review"]
    assert recs[0].score == 1 and recs[0].text == "Late\n\nNever arrived" and recs[0].community == "example.com"
    assert recs[1].parent_id == "abc" and recs[1].extra["kind"] == "company-reply"
    json.dumps([r.extra for r in recs])


def test_only_apps_named_like_the_query_are_read():
    from social_listen.reviews import named_like

    apps = [
        {"appId": "a", "title": "Nubank: conta e cartão"},
        {"appId": "b", "title": "Mercado Pago"},
        {"appId": "c", "title": "Itaú"},
    ]
    assert [a["appId"] for a in named_like(apps, "Nubank")] == ["a"]
    assert [a["appId"] for a in named_like(apps, "com.nu.production")] == ["a"]  # a package id names its hit
    assert named_like(apps, "zzzqqxx") == []
