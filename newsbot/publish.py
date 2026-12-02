from __future__ import annotations

import logging
import time

from .config import env

log = logging.getLogger(__name__)
TCO_LEN = 23  # X counts every URL as 23 chars


def today() -> str:
    return time.strftime("%Y-%m-%d")


def usage(conn, dry_run: bool) -> dict:
    r = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(has_url),0) links, COALESCE(SUM(cost_usd),0) spent "
        "FROM posts WHERE day=? AND dry_run=?",
        (today(), int(dry_run)),
    ).fetchone()
    return {"posts": r["n"], "links": r["links"], "spent": r["spent"]}


def plan_post(text: str, url: str, u: dict, cfg: dict) -> tuple[str, bool, float] | None:
    """Decide link/no-link under the daily caps. Returns (final_text, has_url, cost) or None if capped."""
    p = cfg["posting"]
    if u["posts"] >= p["max_posts_per_day"]:
        return None
    if (u["links"] < p["max_links_per_day"]
            and u["spent"] + p["cost_link_usd"] <= p["daily_budget_usd"]
            and len(text) + 1 + TCO_LEN <= 280):
        return f"{text}\n{url}", True, p["cost_link_usd"]
    if u["spent"] + p["cost_plain_usd"] <= p["daily_budget_usd"] and len(text) <= 280:
        return text, False, p["cost_plain_usd"]
    return None


def _client():
    import tweepy

    keys = [env(k) for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")]
    if not all(keys):
        raise RuntimeError("Missing X_* credentials in .env (needed for --live)")
    return tweepy.Client(consumer_key=keys[0], consumer_secret=keys[1],
                         access_token=keys[2], access_token_secret=keys[3])


def publish_approved(conn, cfg: dict, live: bool) -> int:
    rows = conn.execute("SELECT * FROM items WHERE status='approved' ORDER BY score DESC").fetchall()
    client = _client() if (live and rows) else None
    posted = 0
    for it in rows:
        u = usage(conn, dry_run=not live)
        plan = plan_post(it["post_text"], it["canon_url"], u, cfg)
        if plan is None:
            log.warning("daily cap/budget reached (posts=%d links=%d spent=$%.3f); %d approved item(s) held",
                        u["posts"], u["links"], u["spent"], len(rows) - posted)
            break
        text, has_url, cost = plan
        tweet_id = None
        if live:
            try:
                resp = client.create_tweet(text=text)
                tweet_id = str(resp.data["id"])
            except Exception as exc:
                log.error("X post failed for item %s: %s", it["id"], exc)
                conn.execute("UPDATE items SET status='failed' WHERE id=?", (it["id"],))
                conn.commit()
                continue
        else:
            print(f"\n[DRY-RUN POST ${cost:.3f}{' +link' if has_url else ''}]\n{text}\n")
        conn.execute(
            "INSERT INTO posts(item_id,text,has_url,cost_usd,dry_run,tweet_id,day,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (it["id"], text, int(has_url), cost, int(not live), tweet_id, today(), int(time.time())),
        )
        conn.execute("UPDATE items SET status='posted' WHERE id=?", (it["id"],))
        conn.commit()
        posted += 1
    return posted
