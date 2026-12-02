from __future__ import annotations

import re
import time

_CACHE: dict[int, list[tuple[re.Pattern, float]]] = {}


def _patterns(keywords: dict) -> list[tuple[re.Pattern, float]]:
    key = id(keywords)
    if key not in _CACHE:
        _CACHE[key] = [
            (re.compile(r"(?<![\w])" + re.escape(str(k).lower()) + r"(?![\w])"), float(w))
            for k, w in keywords.items()
        ]
    return _CACHE[key]


def score_item(title: str, summary: str, source_weight: float, published: int,
               keywords: dict, now: int | None = None) -> float:
    now = now or int(time.time())
    text = f"{title} {title} {summary}".lower()  # title counted twice: headline matters more
    kw = sum(w for pat, w in _patterns(keywords) if pat.search(text))
    kw = min(kw, 8.0)
    age_h = max(0.0, (now - published) / 3600)
    recency = 2.0 if age_h < 1 else 1.0 if age_h < 3 else 0.0
    return round(kw * source_weight + recency, 2)


def score_deduped(conn, cfg: dict) -> None:
    """Score 'deduped' items -> 'scored' (>= threshold) or 'low'. Expire stale candidates."""
    p = cfg["pipeline"]
    now = int(time.time())
    max_age = now - int(p["max_age_hours"] * 3600)
    for r in conn.execute("SELECT * FROM items WHERE status='deduped'").fetchall():
        s = score_item(r["title"], r["summary"], r["source_weight"], r["published"], cfg["keywords"], now)
        if r["published"] < max_age:
            status = "expired"
        elif s >= p["score_threshold"]:
            status = "scored"
        else:
            status = "low"
        conn.execute("UPDATE items SET score=?, status=? WHERE id=?", (s, status, r["id"]))
    conn.execute("UPDATE items SET status='expired' WHERE status='scored' AND published<?", (max_age,))
    conn.commit()


def select_candidates(conn, cfg: dict):
    p = cfg["pipeline"]
    return conn.execute(
        "SELECT * FROM items WHERE status='scored' ORDER BY score DESC, published DESC LIMIT ?",
        (p["max_candidates_per_run"],),
    ).fetchall()
