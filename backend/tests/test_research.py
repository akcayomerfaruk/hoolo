from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from core import research
from core.news_sources import SOURCES, TOPICS, Source, topic_named
from core.research import FeedItem, _normalize_url, _parse_feed
from memory.db import get_db
from memory.research import get_interests, update_interests

NOW = datetime.now(UTC)


def headline(title: str, hours_ago: float = 1) -> FeedItem:
    key = "".join(filter(str.isalnum, title))
    return FeedItem(title, f"https://example.com/{key}", NOW - timedelta(hours=hours_ago))


@pytest.fixture
def feeds(isolated_db: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What each source answers; the others have nothing new. An exception means it cannot be reached."""
    answers: dict[str, Any] = {}

    def fetch(source: Source) -> list[FeedItem]:
        answers.setdefault("asked", set()).add(source.topic)
        answer = answers.get(source.id, [])
        if isinstance(answer, Exception):
            raise answer
        return answer  # type: ignore[no-any-return]

    monkeypatch.setattr(research, "_fetch_feed", fetch)
    return answers


def titles(text: str) -> list[str]:
    return [line.split("](")[0].removeprefix("- [") for line in text.splitlines() if line.startswith("- [")]


def brief(topic: str = "", limit: int = 5) -> str:
    return asyncio.run(research.briefing(topic, limit))


def test_a_feed_only_gives_safe_links_and_real_dates() -> None:
    raw = b"""<rss><channel><item><title> Safe title </title><link>https://example.com/a?utm_source=x&amp;keep=1</link>
    <pubDate>Tue, 12 Aug 2026 08:00:00 +0000</pubDate></item>
    <item><title>No</title><link>http://example.com/no</link></item></channel></rss>"""
    assert _parse_feed(raw) == [
        FeedItem("Safe title", "https://example.com/a?keep=1", datetime(2026, 8, 12, 8, tzinfo=UTC))
    ]
    atom = b"""<feed><entry><title>A</title><link href="https://a.com/1"/><updated>2026-08-12T08:00:00Z</updated></entry>
    <entry><title>B</title><link href="https://a.com/2"/><updated>soon</updated></entry></feed>"""
    assert [item.published_at for item in _parse_feed(atom)] == [datetime(2026, 8, 12, 8, tzinfo=UTC), None]
    assert _normalize_url("https://example.com/a#fragment") == "https://example.com/a"


def test_every_topic_has_sources_in_both_languages() -> None:
    for language in ("tr", "en"):
        assert {source.topic for source in SOURCES if source.language == language} == set(TOPICS)
    assert len({source.id for source in SOURCES}) == len({source.feed_url for source in SOURCES}) == len(SOURCES)
    assert all(source.feed_url.startswith("https://") for source in SOURCES)
    assert [topic_named(name) for name in ("SPOR", "sağlık", "Economy", "yapay zeka")] == [
        "sports",
        "health",
        "economy",
        None,
    ]


def test_the_chosen_topics_take_turns_and_nothing_else_is_asked(feeds: dict[str, Any]) -> None:
    update_interests(topics=["sports", "health"], words=[], excluded=[])
    feeds["trt-sports"] = [headline("Maç 1", 1), headline("Maç 2", 2), headline("Maç 3", 3)]
    feeds["ntv-sports"] = [headline("maç 1", 1), headline("Transfer", 9)]
    feeds["trt-health"] = [headline("Aşı", 5), headline("Eski", 24 * 8)]
    assert titles(brief(limit=4)) == ["Aşı", "Maç 1", "Maç 2", "Transfer"]
    assert feeds["asked"] == {"sports", "health"}


def test_own_words_come_first_wherever_they_are(feeds: dict[str, Any]) -> None:
    update_interests(topics=["technology"], words=["Fenerbahçe", "ai"], excluded=["magazin"])
    feeds["webtekno"] = [headline("Yeni telefon"), headline("Magazin dünyası"), headline("Airbus uçağı")]
    feeds["trt-sports"] = [headline("FENERBAHÇE'nin yeni hocası"), headline("Başka maç")]
    assert titles(brief()) == ["FENERBAHÇE'nin yeni hocası", "Yeni telefon", "Airbus uçağı"]


def test_a_common_word_leaves_room_for_the_topics_and_the_other_words(feeds: dict[str, Any]) -> None:
    update_interests(topics=["economy"], words=["zeka", "satranç"], excluded=[])
    feeds["webtekno"] = [headline(f"Zeka {number}", number) for number in range(1, 9)]
    feeds["trt-sports"] = [headline("Satranç kupası")]
    feeds["trt-economy"] = [headline("Faiz")]
    assert titles(brief(limit=5)) == ["Zeka 1", "Satranç kupası", "Zeka 2", "Faiz", "Zeka 3"]


def test_only_own_words_means_only_those(feeds: dict[str, Any]) -> None:
    update_interests(topics=[], words=["satranç"], excluded=["spor"])
    feeds["trt-culture"] = [headline("Sergi")]
    assert brief() == "İlgi alanlarına uyan yeni haber yok."
    assert "sports" not in feeds["asked"]
    feeds["trt-culture"] = [headline("Satrancın tarihi"), headline("Satranç filmi")]
    assert titles(brief()) == ["Satrancın tarihi", "Satranç filmi"]


def test_a_topic_can_be_asked_for_without_being_chosen(feeds: dict[str, Any]) -> None:
    update_interests(topics=["technology"], words=["telefon"], excluded=[])
    feeds["webtekno"] = [headline("Yeni telefon")]
    feeds["trt-economy"] = [headline("Faiz")]
    assert titles(brief("economy")) == ["Faiz"]
    assert "Konular: Dünya" in brief("dedikodu")


def test_a_broken_source_does_not_hide_the_others(feeds: dict[str, Any]) -> None:
    feeds["webtekno"] = RuntimeError("offline")
    feeds["donanimhaber"] = [headline("Ekran kartı")]
    answer = brief()
    assert titles(answer) == ["Ekran kartı"] and "Bazı kaynaklara" in answer
    assert "Ekran kartı" in research.latest_sources()
    for source in SOURCES:
        feeds[source.id] = RuntimeError("offline")
    assert "ulaşılamıyor" in brief()
    assert "Ekran kartı" in research.latest_sources()  # Still the last one that worked.


def test_interests_typed_in_an_earlier_version_still_count(isolated_db: Path) -> None:
    assert get_interests().topics == ["technology"]
    get_db().execute(
        "UPDATE research_preferences SET interests_json = ?, excluded_topics_json = ?",
        ('["Spor", "yapay zeka", "Bilim"]', '["bilim"]'),
    )
    likes = get_interests()
    assert (likes.topics, likes.words, likes.excluded) == (["sports"], ["yapay zeka"], ["bilim"])
    assert update_interests(topics=["science"], words=[" a ", "a"], excluded=["bilim", "b"]).as_dict() == {
        "topics": ["science"],
        "words": ["a"],
        "excluded": ["b"],
    }
