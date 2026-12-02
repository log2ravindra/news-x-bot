from __future__ import annotations

import logging

import requests

from .config import env
from .db import get_meta, set_meta

log = logging.getLogger(__name__)


def auto_approve(conn) -> int:
    cur = conn.execute("UPDATE items SET status='approved' WHERE status='pending'")
    conn.commit()
    return cur.rowcount


def console_review(conn) -> None:
    rows = conn.execute("SELECT * FROM items WHERE status='pending' ORDER BY score DESC").fetchall()
    for it in rows:
        print(f"\n--- item {it['id']} | score {it['score']} | {it['source']} ({it['market']})")
        print(it["post_text"])
        print(it["url"])
        ans = input("[a]pprove / [r]eject / [e]dit / [s]kip > ").strip().lower()
        if ans == "a":
            status = "approved"
        elif ans == "r":
            status = "rejected"
        elif ans == "e":
            new = input("new text > ").strip()
            if new:
                conn.execute("UPDATE items SET post_text=? WHERE id=?", (new[:240], it["id"]))
            status = "approved"
        else:
            continue
        conn.execute("UPDATE items SET status=? WHERE id=?", (status, it["id"]))
    conn.commit()


class Telegram:
    def __init__(self):
        self.token = env("TELEGRAM_BOT_TOKEN")
        self.chat = env("TELEGRAM_CHAT_ID")
        if not (self.token and self.chat):
            raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env for telegram approval")
        self.base = f"https://api.telegram.org/bot{self.token}"

    def _call(self, method: str, **params):
        r = requests.post(f"{self.base}/{method}", json=params, timeout=40)
        r.raise_for_status()
        return r.json()["result"]

    def send_pending(self, conn) -> int:
        rows = conn.execute("SELECT * FROM items WHERE status='pending' AND tg_sent=0 ORDER BY score DESC").fetchall()
        for it in rows:
            body = (f"#{it['id']}  score {it['score']}  {it['source']} ({it['market']})\n\n"
                    f"{it['post_text']}\n\n{it['url']}")
            self._call(
                "sendMessage", chat_id=self.chat, text=body, disable_web_page_preview=True,
                reply_markup={"inline_keyboard": [[
                    {"text": "✅ Approve", "callback_data": f"a:{it['id']}"},
                    {"text": "❌ Reject", "callback_data": f"r:{it['id']}"},
                ]]},
            )
            conn.execute("UPDATE items SET tg_sent=1 WHERE id=?", (it["id"],))
        conn.commit()
        return len(rows)

    def poll(self, conn, wait_seconds: int = 30) -> int:
        offset = int(get_meta(conn, "tg_offset", "0"))
        updates = self._call("getUpdates", offset=offset, timeout=wait_seconds, allowed_updates=["callback_query"])
        handled = 0
        for u in updates:
            offset = u["update_id"] + 1
            cq = u.get("callback_query")
            if not cq:
                continue
            # Only obey the owner's chat - ignore anyone else who finds the bot.
            if str(cq["message"]["chat"]["id"]) != str(self.chat):
                continue
            action, _, item_id = cq["data"].partition(":")
            status = {"a": "approved", "r": "rejected"}.get(action)
            if status and item_id.isdigit():
                conn.execute("UPDATE items SET status=? WHERE id=? AND status='pending'", (status, int(item_id)))
                handled += 1
            self._call("answerCallbackQuery", callback_query_id=cq["id"], text=status or "?")
        set_meta(conn, "tg_offset", str(offset))
        conn.commit()
        return handled
