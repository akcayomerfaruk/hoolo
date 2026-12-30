"""Selected-source RSS research, deliberately limited to safe metadata."""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from memory import research as research_store

MAX_FEED_BYTES = 1_000_000
_TRACKING_PARAMETERS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


@dataclass(frozen=True)
class FeedItem:
    title: str
    url: str
    published_at: str | None


def _clean_text(value: str | None, *, limit: int = 400) -> str:
    text = re.sub(r"\s+", " ", (value or "").replace("\x00", " ")).strip()
    return text[:limit]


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


def _parse_datetime(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value.strip()).astimezone().isoformat(timespec="seconds")
    except (TypeError, ValueError, IndexError):
        return _clean_text(value, limit=80) or None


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


def _fetch_feed(source: dict[str, Any]) -> list[FeedItem]:
    # Sources are curated in migrations; HTTPS/no redirects stops private redirect targets.
    import requests  # Only the news need it.

    response = requests.get(
        source["feed_url"],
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


class ResearchProvider(Protocol):
    """Future paid/search providers implement this small, metadata-only boundary."""

    def fetch(self, source: dict[str, Any]) -> list[FeedItem]: ...


class RssResearchProvider:
    def fetch(self, source: dict[str, Any]) -> list[FeedItem]:
        return _fetch_feed(source)


class ResearchService:
    """Build source-backed briefings without general web-search or page scraping."""

    def __init__(self, provider: ResearchProvider | None = None) -> None:
        self._provider = provider or RssResearchProvider()

    async def briefing(self, *, topic: str = "technology", limit: int = 5) -> str:
        topic = topic.strip().casefold() or "technology"
        if topic != "technology":
            return "Bu sürümde araştırma gündemi yalnızca teknoloji kaynaklarıyla sınırlı."
        limit = max(1, min(limit, 10))
        preferences = research_store.get_preferences()
        if topic in {item.casefold() for item in preferences["excluded_topics"]}:
            return "Bu konu araştırma tercihlerinde hariç tutulmuş."

        sources = research_store.list_sources(category=topic)
        collected: list[tuple[dict[str, Any], FeedItem]] = []
        errors: list[str] = []
        for source in sources:
            try:
                for item in await asyncio.to_thread(self._provider.fetch, source):
                    collected.append((source, item))
            except Exception as exc:  # noqa: BLE001 - one broken feed must not hide the others
                errors.append(f"{source['title']}: {type(exc).__name__}")

        seen_titles: set[str] = set()
        item_ids: list[str] = []
        rendered: list[str] = []
        for source, item in collected:
            key = _title_key(item.title)
            if not key or key in seen_titles:
                continue
            seen_titles.add(key)
            item_id = research_store.upsert_item(
                source_id=source["id"],
                normalized_url=item.url,
                url=item.url,
                title=item.title,
                title_key=key,
                published_at=item.published_at,
            )
            item_ids.append(item_id)
            rendered.append(
                f"- [{item.title}]({item.url}) — {source['title']}"
                + (f" ({item.published_at})" if item.published_at else "")
            )
            if len(rendered) >= limit:
                break

        status = "failed" if not rendered else ("partial" if errors else "completed")
        saved = research_store.create_briefing(topic=topic, status=status, item_ids=item_ids, errors=errors)
        if not rendered:
            return "Seçili kaynaklardan şu anda başlık alınamadı. Daha sonra tekrar deneyebilirsin."
        note = "\n\nBazı kaynaklar bu turda alınamadı." if errors else ""
        return (
            "Güvenilir kaynaklardan teknoloji gündemi:\n"
            + "\n".join(rendered)
            + f"\n\nAraştırma kaydı: {saved['id']}"
            + note
        )

    def latest_sources(self, *, topic: str = "technology") -> str:
        briefing = research_store.latest_briefing(topic=topic)
        if briefing is None:
            return "Henüz kayıtlı bir araştırma özeti yok. Önce teknoloji gündemini araştırabilirim."
        items = research_store.get_items(briefing["item_ids"])
        if not items:
            return "Bu araştırma özetinde kaynak maddesi yok."
        return "Son araştırmanın kaynakları:\n" + "\n".join(
            f"- [{item['title']}]({item['url']}) — {item['source_title']}" for item in items
        )


research_service = ResearchService()
