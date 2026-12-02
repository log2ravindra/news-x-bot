from __future__ import annotations

import logging
import re

from .config import env

log = logging.getLogger(__name__)

SYSTEM = (
    "You write short, factual posts for X about financial and breaking news. "
    "Rules: max {n} characters; plain, neutral tone; no hype, no predictions, no investment advice; "
    "use ONLY facts and numbers present in the provided headline/summary; do not invent figures; "
    "no hashtags, no emojis, no links; end with 'via {source}'. Output only the post text."
)

_NUM = re.compile(r"\$?\d[\d,]*\.?\d*%?")


def numbers_grounded(post: str, source_text: str) -> bool:
    """Every number in the post must appear in the source text (blocks hallucinated figures)."""
    src = source_text.replace(",", "")
    for m in _NUM.findall(post):
        n = m.replace(",", "").lstrip("$").rstrip("%").rstrip(".")
        if n and n not in src:
            return False
    return True


def fallback_text(item, max_chars: int) -> str:
    tail = f" — via {item['source']}"
    title = item["title"]
    room = max_chars - len(tail)
    if len(title) > room:
        title = title[: room - 1].rstrip() + "…"
    return title + tail


def _clip(text: str, max_chars: int) -> str:
    text = text.strip().strip('"').strip()
    return text if len(text) <= max_chars else text[: max_chars - 1].rstrip() + "…"


def generate_post(item, cfg: dict) -> str:
    llm = cfg["llm"]
    max_chars = int(llm["max_chars"]) - len(cfg["posting"].get("disclaimer_footer", "") or "")
    key = env("ANTHROPIC_API_KEY")
    text = None
    if llm.get("enabled") and key:
        try:
            import anthropic

            client = anthropic.Anthropic(api_key=key)
            msg = client.messages.create(
                model=llm["model"],
                max_tokens=200,
                system=SYSTEM.format(n=max_chars, source=item["source"]),
                messages=[{"role": "user",
                           "content": f"Headline: {item['title']}\nSummary: {item['summary']}\nSource: {item['source']}"}],
            )
            text = _clip(msg.content[0].text, max_chars)
            if not numbers_grounded(text, f"{item['title']} {item['summary']}"):
                log.warning("ungrounded numbers, using fallback for item %s", item["id"])
                text = None
        except Exception as exc:
            log.warning("LLM failed (%s); using fallback", exc)
    if not text:
        text = fallback_text(item, max_chars)
    footer = cfg["posting"].get("disclaimer_footer") or ""
    return f"{text} {footer}".strip()


def generate_pending(conn, cfg: dict, candidates) -> int:
    n = 0
    for it in candidates:
        text = generate_post(it, cfg)
        conn.execute("UPDATE items SET post_text=?, status='pending' WHERE id=?", (text, it["id"]))
        n += 1
    conn.commit()
    return n
