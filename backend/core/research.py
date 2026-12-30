"""Headlines of the chosen publishers. Only titles, links and dates are read, never the pages themselves."""

from __future__ import annotations

import asyncio
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from itertools import zip_longest
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from core.folding import fold
from core.messages import current_language, text
from core.news_sources import SOURCES, TOPIC_NAMES, TOPICS, Source, Topic, topic_named
from memory import research as research_store
from memory.research import Interests

logger = logging.getLogger(__name__)

MAX_FEED_BYTES = 1_000_000
MAX_AGE = timedelta(days=7)
SHORT_WORD = 3
_TRACKING_PARAMETERS = {"at_campaign", "at_medium", "fbclid", "gclid", "mc_cid", "mc_eid"}


@dataclass(frozen=True)
class FeedItem:
    title: str
    url: str
    published_at: datetime | None


@dataclass(frozen=True)
class Headline:
    source: Source
    item: FeedItem


def _clean_text(value: str | None, *, limit: int = 400) -> str:
    return re.sub(r"\s+", " ", (value or "").replace("\x00", " ")).strip()[:limit]


def _title_key(title: str) -> str:
    return re.sub(r"[^\w]+", "", title.casefold(), flags=re.UNICODE)[:400]


def _normalize_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            return None
        query = [
            (key, item)
            for key, item in parse_qsl(parsed.query, keep_blank_values=True)
            if not key.casefold().startswith("utm_") and key.casefold() not in _TRACKING_PARAMETERS
        ]
        return urlunsplit(("https", parsed.netloc.casefold(), parsed.path or "/", urlencode(query), ""))
    except ValueError:
        return None


def _parse_datetime(value: str) -> datetime | None:
    """RSS writes dates like an e-mail, Atom in the ISO format."""
    for parse in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            parsed = parse(value.strip())
        except (TypeError, ValueError, IndexError):
            continue
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _element_text(parent: ET.Element, names: set[str]) -> str:
    for child in parent:
        if child.tag.rsplit("}", 1)[-1] in names:
            return _clean_text(child.text)
    return ""


def _parse_feed(raw: bytes) -> list[FeedItem]:
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("RSS belgesi güvenli olmayan XML bildirimi içeriyor.")
    root = ET.fromstring(raw)  # noqa: S314 - DTD and entity declarations were rejected above
    entries = [element for element in root.iter() if element.tag.rsplit("}", 1)[-1] in {"item", "entry"}]
    items: list[FeedItem] = []
    for entry in entries:
        title = _element_text(entry, {"title"})
        link = ""
        for child in entry:
            if child.tag.rsplit("}", 1)[-1] == "link":
                link = _clean_text(child.get("href") or child.text, limit=2048)
                if link:
                    break
        normalized = _normalize_url(link)
        if title and normalized:
            items.append(
                FeedItem(
                    title=title,
                    url=normalized,
                    published_at=_parse_datetime(_element_text(entry, {"pubDate", "published", "updated"})),
                )
            )
    return items


def _fetch_feed(source: Source) -> list[FeedItem]:
    # Only the publishers of `news_sources`; refusing redirects keeps it that way.
    import requests  # Only the news need it.

    response = requests.get(
        source.feed_url,
        headers={"User-Agent": "Hoolo/1.0 research metadata"},
        timeout=10,
        allow_redirects=False,
        stream=True,
    )
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}")
    content = bytearray()
    for chunk in response.iter_content(chunk_size=32_768):
        content.extend(chunk)
        if len(content) > MAX_FEED_BYTES:
            raise RuntimeError("RSS yanıtı çok büyük")
    return _parse_feed(bytes(content))


def _mentions(title: str, words: list[str]) -> bool:
    """Whether a headline is about one of the words, with whatever ending they have there."""
    title = fold(title)
    for word in map(fold, words):
        # "ai" must not find "airline", but "fenerbahce" has to find "fenerbahcenin".
        ending = r"(?!\w)" if len(word) <= SHORT_WORD else ""
        if re.search(rf"(?<!\w){re.escape(word)}{ending}", title):
            return True
    return False


def _is_recent(item: FeedItem, now: datetime) -> bool:
    return item.published_at is None or now - item.published_at <= MAX_AGE


def _in_turn(lists: list[list[Headline]]) -> list[Headline]:
    """One of each list after the other, so that no publisher and no topic fills the briefing alone."""
    return [headline for row in zip_longest(*lists) for headline in row if headline is not None]


async def _collect(sources: list[Source]) -> tuple[list[list[Headline]], bool]:
    """The recent headlines of every source, the newest first, and whether a source failed."""
    answers = await asyncio.gather(
        *(asyncio.to_thread(_fetch_feed, source) for source in sources), return_exceptions=True
    )
    now = datetime.now(UTC)
    found: list[list[Headline]] = []
    for source, answer in zip(sources, answers, strict=True):
        if isinstance(answer, BaseException):
            logger.info("Haber kaynağı okunamadı (%s): %s", source.id, type(answer).__name__)
            continue
        recent = [item for item in answer if _is_recent(item, now)]
        recent.sort(key=lambda item: item.published_at or now - MAX_AGE, reverse=True)
        found.append([Headline(source, item) for item in recent])
    return found, len(found) < len(sources)


def _choose(found: list[list[Headline]], topics: list[Topic], likes: Interests, limit: int) -> list[Headline]:
    """What mentions the user's own words first, then the chosen topics in turn."""
    wanted = [[one for one in headlines if not _mentions(one.item.title, likes.excluded)] for headlines in found]
    mentioned = _in_turn(
        [
            _in_turn([[one for one in headlines if _mentions(one.item.title, [word])] for headlines in wanted])
            for word in likes.words
        ]
    )
    by_topic = _in_turn(
        [
            _in_turn([headlines for headlines in wanted if headlines and headlines[0].source.topic == topic])
            for topic in topics
        ]
    )
    chosen: dict[str, Headline] = {}

    def add(headlines: list[Headline], up_to: int) -> None:
        for one in headlines:
            key = _title_key(one.item.title)
            if key and len(chosen) < up_to:
                chosen.setdefault(key, one)

    # A common word would fill the whole briefing, so half of it belongs to the topics.
    add(mentioned, (limit + 1) // 2)
    add(by_topic, limit)
    add(mentioned, limit)
    return list(chosen.values())


def _line(headline: Headline) -> str:
    item = headline.item
    when = f" ({item.published_at.astimezone():%d.%m. %H:%M})" if item.published_at else ""
    return f"- [{item.title}]({item.url}) — {headline.source.title}{when}"


async def briefing(topic: str = "", limit: int = 5) -> str:
    """Headlines about one topic, or about what the user chose in the settings."""
    likes = research_store.get_interests()
    asked = topic_named(topic) if topic.strip() else None
    if topic.strip() and asked is None:
        known = ", ".join(text(*names) for names in TOPIC_NAMES.values())
        return text(f"Bu konuda kaynak yok. Konular: {known}.", f"There is no source for this. Topics: {known}.")
    # Without any choice there is something of everything.
    topics = [asked] if asked else likes.topics or ([] if likes.words else list(TOPICS))
    # The user's own words may appear anywhere, except in a topic that is not wanted.
    unwanted = {topic_named(word) for word in likes.excluded}
    searched = topics if asked or not likes.words else [one for one in TOPICS if one not in unwanted]
    language = current_language()
    sources = [source for source in SOURCES if source.language == language and source.topic in searched]

    found, incomplete = await _collect(sources)
    chosen = _choose(found, topics, likes, max(1, min(limit, 10)))
    research_store.save_briefing(
        topic=asked or "interests",
        status="failed" if not chosen else "partial" if incomplete else "completed",
        headlines=[(one.source, one.item, _title_key(one.item.title)) for one in chosen],
    )
    if not found:
        return text("Haber kaynaklarına şu anda ulaşılamıyor.", "The news sources cannot be reached right now.")
    if not chosen:
        return text("İlgi alanlarına uyan yeni haber yok.", "There is no recent news about your interests.")
    names = ", ".join([*(text(*TOPIC_NAMES[one]) for one in topics), *([] if asked else likes.words)])
    note = text("\n\nBazı kaynaklara ulaşılamadı.", "\n\nSome sources could not be reached.") if incomplete else ""
    return text(f"Haberler ({names}):\n", f"News ({names}):\n") + "\n".join(map(_line, chosen)) + note


def latest_sources() -> str:
    items = research_store.latest_items()
    if not items:
        return text("Henüz hazırlanmış bir haber özeti yok.", "There is no news briefing yet.")
    return text("Son haber özetinin kaynakları:\n", "The sources of the last briefing:\n") + "\n".join(
        f"- [{item['title']}]({item['url']}) — {item['source_title']}" for item in items
    )
