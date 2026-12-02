from __future__ import annotations

import calendar
import html
import logging
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import requests

log = logging.getLogger(__name__)

UA = "Mozilla/5.0 (compatible; news-x-bot/0.1; personal research)"
_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
             "fbclid", "gclid", "cmpid", "taid", "mod", "siteid", "ocid", "guccounter"}


def canon_url(url: str) -> str:
    p = urlsplit(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query) if k.lower() not in _TRACKING]
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, urlencode(q), ""))


def clean_text(s: str, limit: int = 600) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def fetch_feed(feed: dict, timeout: int = 15) -> list[dict]:
    resp = requests.get(feed["url"], headers={"User-Agent": UA}, timeout=timeout)
    resp.raise_for_status()
    parsed = feedparser.parse(resp.content)
    now = int(time.time())
    out = []
    for e in parsed.entries:
        link, title = e.get("link"), clean_text(e.get("title", ""), 300)
        if not link or not title:
            continue
        ts = e.get("published_parsed") or e.get("updated_parsed")
        published = calendar.timegm(ts) if ts else now
        out.append({
            "url": link,
            "canon_url": canon_url(link),
            "title": title,
            "summary": clean_text(e.get("summary", "")),
            "source": feed["name"],
            "market": feed.get("market", "US"),
            "source_weight": float(feed.get("weight", 1.0)),
            "published": min(published, now),
            "fetched_at": now,
        })
    return out


def ingest_all(conn, cfg: dict) -> int:
    """Fetch every feed; insert unseen items. Returns number of new items."""
    timeout = cfg["pipeline"].get("request_timeout", 15)
    allowed = set(cfg.get("markets", []))
    new = 0
    for feed in cfg["feeds"]:
        if allowed and feed.get("market", "US") not in allowed:
            continue
        try:
            items = fetch_feed(feed, timeout)
        except Exception as exc:  # one bad feed must not stop the run
            log.warning("feed failed: %s (%s)", feed["name"], exc)
            continue
        for it in items:
            cur = conn.execute(
                """INSERT OR IGNORE INTO items
                   (canon_url,url,title,summary,source,market,source_weight,published,fetched_at)
                   VALUES (:canon_url,:url,:title,:summary,:source,:market,:source_weight,:published,:fetched_at)""",
                it,
            )
            new += cur.rowcount
        conn.commit()
        log.info("feed ok: %s (%d entries)", feed["name"], len(items))
    return new
