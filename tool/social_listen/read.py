"""Read any page as markdown through the stealth browser (for pages that refuse ordinary fetchers)."""

from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlparse

from .common import browser

WARMUP = {"www.reddit.com": "https://www.reddit.com/r/AskWomen/", "reddit.com": "https://www.reddit.com/r/AskWomen/"}
BLOCKED = ("blocked by network security", "Just a moment", "Verify you are human", "Access Denied")


def _private_host(host: str) -> bool:
    """Refuse local and private-network addresses, so a page or a prompt cannot make the browser read
    this machine's files or internal services."""
    host = host.strip("[]").lower()
    if host in ("localhost", "") or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        addrs = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            addrs = [ipaddress.ip_address(i[4][0].split("%")[0]) for i in socket.getaddrinfo(host, None)]
        except OSError:
            return True  # cannot resolve: refuse rather than guess
    return not addrs or any(not a.is_global for a in addrs)


def read(url: str, locale: str = "en-US", wait_ms: int = 5000) -> tuple[str, bool]:
    """Return (markdown, ok). ok is False when the page still looks like a block page."""
    from markdownify import markdownify

    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or _private_host(parts.hostname or ""):
        raise SystemExit(f"read: only public http(s) pages, not {url!r}")
    host = parts.netloc
    with browser(locale) as page:
        if host in WARMUP:
            page.goto(WARMUP[host], wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(wait_ms)
        html = page.evaluate("""() => { const c = document.body.cloneNode(true);
            c.querySelectorAll('script,style,noscript,svg,iframe').forEach(e => e.remove());
            c.querySelectorAll('a[href]').forEach(a => a.setAttribute('href', a.href)); return c.innerHTML; }""")
        title = page.title()
    md = markdownify(html, heading_style="ATX")
    lines, seen = [], set()
    for line in (l.rstrip() for l in md.splitlines()):
        key = line.strip()
        if key and key in seen and len(key) > 30:
            continue
        seen.add(key)
        lines.append(line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    ok = len(text.split()) > 60 and not any(b in text[:600] for b in BLOCKED)
    return f"# {title}\n\nsource: {url}\n\n{text}\n", ok
