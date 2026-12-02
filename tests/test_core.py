import time

from newsbot.dedupe import find_duplicate, similarity
from newsbot.generate import fallback_text, numbers_grounded
from newsbot.ingest import canon_url
from newsbot.publish import plan_post
from newsbot.score import score_item

KW = {"fed": 2, "rate cut": 2.5, "plunge": 2}
CFG = {"posting": {"max_posts_per_day": 3, "max_links_per_day": 1, "daily_budget_usd": 0.25,
                   "cost_plain_usd": 0.015, "cost_link_usd": 0.20}}


def test_canon_url_strips_tracking_and_fragment():
    assert canon_url("HTTPS://Site.com/a/b/?utm_source=x&id=5#top") == "https://site.com/a/b?id=5"


def test_similar_headlines_are_duplicates():
    a = "Fed cuts interest rates by 25 basis points"
    b = "Federal Reserve cuts interest rates by 25 basis points"
    assert similarity(a, b) >= 0.55
    assert find_duplicate(a, [(1, b)], 0.55) == 1
    assert find_duplicate(a, [(2, "Apple unveils new iPhone lineup")], 0.55) is None


def test_score_keywords_and_recency():
    now = int(time.time())
    hot = score_item("Fed rate cut sends stocks to plunge", "", 1.0, now - 600, KW, now)
    cold = score_item("Local bakery opens", "", 1.0, now - 600, KW, now)
    assert hot > 3.0 > cold
    assert score_item("Fed rate cut", "", 1.0, now - 4 * 3600, KW, now) < hot


def test_numbers_guardrail():
    src = "S&P 500 falls 2.1% to 5,200 as yields rise"
    assert numbers_grounded("S&P 500 down 2.1% to 5,200 via CNBC", src)
    assert not numbers_grounded("S&P 500 down 3.4% via CNBC", src)


def test_fallback_text_fits():
    item = {"title": "x" * 400, "source": "CNBC"}
    assert len(fallback_text(item, 240)) <= 240


def test_budget_plan():
    u = {"posts": 0, "links": 0, "spent": 0.0}
    text, has_url, cost = plan_post("hello", "https://x.co/a", u, CFG)
    assert has_url and cost == 0.20 and text.endswith("https://x.co/a")
    # link quota used -> plain post
    _, has_url, cost = plan_post("hello", "https://x.co/a", {"posts": 1, "links": 1, "spent": 0.20}, CFG)
    assert not has_url and cost == 0.015
    # budget exhausted
    assert plan_post("hello", "u", {"posts": 1, "links": 1, "spent": 0.24}, CFG) is None
    # post cap
    assert plan_post("hello", "u", {"posts": 3, "links": 0, "spent": 0.0}, CFG) is None
