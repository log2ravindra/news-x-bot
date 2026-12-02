from __future__ import annotations

import argparse
import logging
import time

from . import approve, db, generate, ingest, publish, score
from .config import load_config
from .dedupe import dedupe_new

log = logging.getLogger("newsbot")


def run_pipeline(conn, cfg: dict) -> None:
    new = ingest.ingest_all(conn, cfg)
    dups = dedupe_new(conn, cfg)
    score.score_deduped(conn, cfg)
    cands = score.select_candidates(conn, cfg)
    drafted = generate.generate_pending(conn, cfg, cands)
    log.info("ingested=%d duplicates=%d drafted=%d", new, dups, drafted)


def cmd_run_once(args, cfg) -> None:
    conn = db.connect(cfg["db_path"])
    mode = args.approval or cfg["posting"]["approval"]
    run_pipeline(conn, cfg)
    if mode == "auto":
        approve.auto_approve(conn)
    elif mode == "console":
        approve.console_review(conn)
    else:
        tg = approve.Telegram()
        tg.send_pending(conn)
        log.info("sent to Telegram; run `serve --approval telegram` to collect decisions")
    n = publish.publish_approved(conn, cfg, live=args.live)
    log.info("published=%d (%s)", n, "LIVE" if args.live else "dry-run")


def cmd_serve(args, cfg) -> None:
    conn = db.connect(cfg["db_path"])
    mode = args.approval or cfg["posting"]["approval"]
    if mode == "console":
        raise SystemExit("serve needs --approval telegram or auto")
    tg = approve.Telegram() if mode == "telegram" else None
    interval = cfg["serve"]["interval_minutes"] * 60
    log.info("serving every %d min (%s, %s)", interval // 60, mode, "LIVE" if args.live else "dry-run")
    next_run = 0.0
    while True:
        try:
            if time.time() >= next_run:
                run_pipeline(conn, cfg)
                next_run = time.time() + interval
                if tg:
                    tg.send_pending(conn)
                else:
                    approve.auto_approve(conn)
            if tg:
                tg.poll(conn, wait_seconds=30)
            else:
                time.sleep(30)
            publish.publish_approved(conn, cfg, live=args.live)
        except KeyboardInterrupt:
            break
        except Exception:
            log.exception("loop error; continuing")
            time.sleep(30)


def cmd_stats(args, cfg) -> None:
    conn = db.connect(cfg["db_path"])
    for r in conn.execute("SELECT status, COUNT(*) n FROM items GROUP BY status ORDER BY n DESC"):
        print(f"{r['status']:<10} {r['n']}")
    for dry in (1, 0):
        u = publish.usage(conn, bool(dry))
        print(f"today {'dry-run' if dry else 'LIVE   '}: posts={u['posts']} links={u['links']} spent=${u['spent']:.3f}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="newsbot")
    ap.add_argument("--config", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("run-once", cmd_run_once), ("serve", cmd_serve), ("stats", cmd_stats)):
        sp = sub.add_parser(name)
        sp.set_defaults(fn=fn)
        if name != "stats":
            sp.add_argument("--live", action="store_true", help="really post to X (default: dry-run)")
            sp.add_argument("--approval", choices=["console", "telegram", "auto"], default=None)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args.fn(args, load_config(args.config))


if __name__ == "__main__":
    main()
