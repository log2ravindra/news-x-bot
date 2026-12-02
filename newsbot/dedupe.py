from __future__ import annotations

import re

_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "has", "have", "will",
    "its", "his", "her", "their", "after", "over", "into", "about", "says", "say", "amid",
    "new", "how", "why", "what", "who", "you", "your", "not", "but", "can", "may", "more",
}


def tokens(title: str) -> set[str]:
    words = re.findall(r"[a-z0-9$%&.]+", title.lower())
    return {w.strip(".") for w in words if len(w.strip(".")) > 2 and w not in _STOP}


def similarity(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def find_duplicate(title: str, recent: list[tuple[int, str]], threshold: float) -> int | None:
    """recent: [(item_id, title)]. Returns id of the best match >= threshold, else None."""
    best_id, best = None, 0.0
    for item_id, other in recent:
        s = similarity(title, other)
        if s >= threshold and s > best:
            best_id, best = item_id, s
    return best_id


def dedupe_new(conn, cfg: dict) -> int:
    """Mark 'new' items that duplicate an earlier non-duplicate item in the window."""
    import time

    p = cfg["pipeline"]
    cutoff = int(time.time()) - int(p["dedupe_window_hours"] * 3600)
    dups = 0
    new_items = conn.execute("SELECT id,title FROM items WHERE status='new' ORDER BY id").fetchall()
    for row in new_items:
        recent = [
            (r["id"], r["title"])
            for r in conn.execute(
                "SELECT id,title FROM items WHERE id<? AND status!='duplicate' AND published>=?",
                (row["id"], cutoff),
            )
        ]
        dup_of = find_duplicate(row["title"], recent, p["dedupe_similarity"])
        if dup_of is not None:
            conn.execute("UPDATE items SET status='duplicate', dup_of=? WHERE id=?", (dup_of, row["id"]))
            dups += 1
        else:
            conn.execute("UPDATE items SET status='deduped' WHERE id=?", (row["id"],))
    conn.commit()
    return dups
