# news-x-bot

POC: ingest financial/breaking-news RSS feeds → dedupe → score → draft a post with Claude → human approval → post to X.

```
RSS feeds → ingest → dedupe → score → Claude draft (+number guardrail) → approve → X API
                         SQLite (data/newsbot.db): items, posts, meta
```

## Setup (Windows / PowerShell)

```powershell
winget install Python.Python.3.12        # if Python isn't installed; reopen the terminal afterwards
cd news-x-bot
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env                   # fill in keys as you get them
pytest -q
```

## Run

```powershell
python -m newsbot run-once                          # dry-run, approve in the console
python -m newsbot run-once --approval auto          # dry-run, auto-approve (prints would-be posts)
python -m newsbot stats                             # item counts + today's posts/spend
python -m newsbot serve --approval telegram         # loop: fetch, send to Telegram, wait for taps
python -m newsbot run-once --live                   # REALLY posts to X (needs X_* keys)
```

Everything is **dry-run unless you pass `--live`**.

## Cost controls (config.yaml → posting)
- `daily_budget_usd` hard cap, checked before every post (default $1.00)
- `max_links_per_day` — posts with a URL cost ~$0.20, plain ~$0.015; extra items post text-only ("via Source")
- `max_posts_per_day`

## Safety
- LLM output is rejected (falls back to the headline) if it contains a number not present in the source.
- Telegram callbacks are accepted only from your `TELEGRAM_CHAT_ID`.
- Keep approval on `console`/`telegram` until you trust the output; `auto` is for testing.
- Post summaries + a link, never article text. Consider labelling the account as automated and adding
  `disclaimer_footer: "Not financial advice."` in config.yaml.

## Tuning
Edit `config.yaml`: feeds (add global ones, set `market` and `weight`), `keywords`, `score_threshold`, `max_age_hours`.
Feed URLs can change; failed feeds are logged and skipped.

## Next steps
Full-article extraction (`trafilatura`), market-data context (`yfinance`), SEC 8-K feed, embedding-based dedupe,
per-region posting hours, engagement metrics.
