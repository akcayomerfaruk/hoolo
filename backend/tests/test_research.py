import asyncio

from core.research import FeedItem, ResearchService, _normalize_url, _parse_feed
from memory.research import get_items, latest_briefing


def test_parse_feed_keeps_only_safe_https_metadata() -> None:
    raw = b"""<rss><channel><item><title> Safe title </title><link>https://example.com/a?utm_source=x&amp;keep=1</link><pubDate>Tue, 12 Aug 2026 08:00:00 +0000</pubDate></item><item><title>No</title><link>http://example.com/no</link></item></channel></rss>"""
    items = _parse_feed(raw)
    assert len(items) == 1
    assert items[0].title == "Safe title"
    assert items[0].url == "https://example.com/a?keep=1"
    assert _normalize_url("https://example.com/a#fragment") == "https://example.com/a"


def test_research_briefing_deduplicates_and_persists(isolated_db, monkeypatch) -> None:
    responses = iter(
        [
            [FeedItem("Same headline", "https://one.example/a", "2026-08-12T08:00:00+00:00")],
            [FeedItem("Same headline", "https://two.example/a", "2026-08-12T09:00:00+00:00")],
            [FeedItem("Second headline", "https://three.example/a", None)],
        ]
    )
    monkeypatch.setattr("core.research._fetch_feed", lambda _source: next(responses))
    result = asyncio.run(ResearchService().briefing())
    briefing = latest_briefing()
    assert result.count("Same headline") == 1
    assert briefing is not None and briefing["status"] == "completed"
    assert len(get_items(briefing["item_ids"])) == 2


def test_research_partial_failure_keeps_available_sources(isolated_db, monkeypatch) -> None:
    calls = 0

    def fetch(_source):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("offline")
        return [FeedItem(f"headline {calls}", f"https://example{calls}.com/a", None)]

    monkeypatch.setattr("core.research._fetch_feed", fetch)
    result = asyncio.run(ResearchService().briefing())
    briefing = latest_briefing()
    assert "Bazı kaynaklar" in result
    assert briefing is not None and briefing["status"] == "partial"
