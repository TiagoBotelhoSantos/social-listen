"""Reclame Aqui (Brazil's biggest complaint site): company search, complaints and the company's replies, logged out.

Measured 07/12/2026 (Brazilian residential IP):
- The site is behind Cloudflare, but curl_cffi (chrome TLS) gets 200 on the HTML pages, so no browser is needed.
- The page scripts call a public JSON API that answers logged out as long as the request carries
  Origin/Referer https://www.reclameaqui.com.br (without them the iosearch and iosite hosts answer 403):
  iosearch.reclameaqui.com.br/raichu-io-site-search-v1/companies/search/<name> -> companies (id, shortname, score);
  api.reclameaqui.com.br/public-complaint-read-service/api/complaints/company/<id>?status=<S>&size=50&page=<n>
  -> {S: {items, page, total, totalPages}}, S in LATEST, ANSWERED, EVALUATED, SOLVED (NOT_ANSWERED: HTTP 400);
  .../api/complaint/<id> -> full text and `interactions` (type ANSWER = company reply, REPLY = consumer's rejoinder,
  FINAL_ANSWER = the consumer's closing grade).
- The list truncates descriptions at ~100 characters, so each complaint costs one more request for the full text.
- Names, e-mails and phones in the text come already masked by the site ("*****").
"""

from __future__ import annotations

import re
import time
import urllib.parse

from .common import Record, Writer, log
from .forums import html_text, http_json

BRASILIA = "-03:00"  # the API gives local times without a zone: 14:59 for a complaint read at 18:09 UTC (07/12/2026)


def _local(ts: str | None) -> str | None:
    return ts + BRASILIA if ts and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?", ts) else ts


SITE = "https://www.reclameaqui.com.br"
SEARCH = "https://iosearch.reclameaqui.com.br/raichu-io-site-search-v1/companies/search/"
READ = "https://api.reclameaqui.com.br/public-complaint-read-service/api"
HEADERS = {"Origin": SITE, "Referer": SITE + "/"}
STATUSES = ("LATEST", "ANSWERED", "EVALUATED", "SOLVED")


def search_company(query: str, n: int = 5) -> list[dict]:
    d = http_json(SEARCH + urllib.parse.quote(query), headers=HEADERS) or {}
    return d.get("companies", [])[:n]


def resolve_company(query: str) -> dict | None:
    """A company page URL, a shortname (nubank) or a free-text name -> the best matching company."""
    m = re.search(r"reclameaqui\.com\.br/empresa/([^/?#]+)", query)
    q = m.group(1) if m else query
    found = search_company(q)
    exact = [c for c in found if c.get("shortname") == q]
    return (exact or found or [None])[0]


def complaints_page(company_id: str, status: str, page: int) -> tuple[list[dict], int]:
    d = http_json(f"{READ}/complaints/company/{company_id}?status={status}&size=50&page={page}", headers=HEADERS) or {}
    block = d.get(status) or {}
    return block.get("items", []), block.get("totalPages", 0)


def complaint_detail(cid: str) -> dict | None:
    return http_json(f"{READ}/complaint/{cid}", headers=HEADERS)


def complaint_records(c: dict, company_name: str | None = None) -> list[Record]:
    """Complaint -> a `post` plus one `comment` per company reply or consumer rejoinder; the closing grade goes into score."""
    cid = c["id"]
    url = f"{SITE}/{c.get('companyShortname')}/{c['url']}/"
    name = company_name or c.get("companyName")
    inter = c.get("interactions") or []
    grade = next((i.get("message") for i in inter if i.get("type") == "FINAL_ANSWER"), None) or c.get("score")
    score = int(grade) if str(grade or "").isdigit() else None
    out = [
        Record(
            "reclameaqui",
            "post",
            url,
            text=(c.get("title", "") + "\n\n" + html_text(c.get("description", ""), False)).strip(),
            id=cid,
            thread_url=url,
            thread_title=c.get("title"),
            created=_local(c.get("created")),
            score=score,
            replies=sum(1 for i in inter if i.get("type") in ("ANSWER", "REPLY")),
            lang="pt",
            community=name,
            via="public-api",
            extra={
                "status": c.get("status"),
                "solved": c.get("solved"),
                "evaluated": c.get("evaluated"),
                "city": c.get("userCity"),
                "state": c.get("userState"),
                "company_id": c.get("companyId"),
                "category": (c.get("category") or {}).get("name"),
                "problem": (c.get("problemType") or {}).get("name"),
                "product": (c.get("productType") or {}).get("name"),
                "score_meaning": "consumer grade 0-10",
            },
        )
    ]
    for i in inter:
        if i.get("type") == "FINAL_ANSWER" or not i.get("message"):
            continue
        company_side = i.get("type") == "ANSWER"
        out.append(
            Record(
                "reclameaqui",
                "comment",
                f"{url}#{i['id']}",
                text=html_text(i["message"], False),
                id=i["id"],
                parent_id=cid,
                thread_url=url,
                thread_title=c.get("title"),
                created=_local(i.get("created")),
                lang="pt",
                community=name,
                via="public-api",
                extra={"kind": "company-reply" if company_side else "consumer-" + str(i.get("type")).lower()},
            )
        )
    return out


def collect(w: Writer, query: str, limit: int = 10, comments: int = 100, status: str = "LATEST", **_) -> None:
    """`limit` complaints (newest first for LATEST) of the best matching company, each with its replies.
    status: LATEST | ANSWERED | EVALUATED | SOLVED. `comments` caps replies kept per complaint."""
    company = resolve_company(query)
    if not company:
        log(f"  reclameaqui: no company for {query!r}")
        return
    cid, name = company["id"], company.get("companyName")
    log(f"  reclameaqui: {name} (id {cid}, score {company.get('finalScore')})")
    got, page = 0, 1
    while got < limit and page <= 200:
        items, pages = complaints_page(cid, status, page)
        if not items:
            break
        for it in items:
            if got >= limit:
                break
            try:
                detail = complaint_detail(it["id"])
                if not detail:
                    log(f"  skipped {it['id']}: no detail")
                    continue
                recs = complaint_records(detail, name)
                for r in recs[: comments + 1]:
                    w.write(r)
                got += 1
                log(f"  {recs[0].url}: {len(recs) - 1} replies")
            except Exception as exc:
                log(f"  skipped {it.get('id')}: {exc}")
            time.sleep(0.4)
        if page >= pages:
            break
        page += 1


def collect_urls(w: Writer, urls: list[str], comments: int = 100) -> None:
    """Complaint URLs (/<company>/<title>_<id>/) or company pages (/empresa/<name>/, the latest 10 complaints)."""
    for url in urls:
        m = re.search(r"_([A-Za-z0-9_-]{16})/?(?:[?#].*)?$", url)
        try:
            if m:
                detail = complaint_detail(m.group(1))
                if not detail:
                    log(f"  skipped {url}: no such complaint")
                    continue
                recs = complaint_records(detail)
                for r in recs[: comments + 1]:
                    w.write(r)
                log(f"  {url}: {len(recs) - 1} replies")
            else:
                collect(w, url, limit=10, comments=comments)
        except Exception as exc:
            log(f"  skipped {url}: {exc}")
