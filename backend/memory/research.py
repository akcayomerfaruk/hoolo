"""What the user likes to read about, and the briefings that were made of it."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from core.news_sources import TOPICS, Source, Topic, topic_named
from memory.db import get_db


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Interests:
    topics: list[Topic]
    #: Headlines with these words come first.
    words: list[str]
    #: Headlines with these words are left out.
    excluded: list[str]

    def as_dict(self) -> dict[str, list[str]]:
        return asdict(self)


def get_interests() -> Interests:
    """Topics and words are saved in one list, and may have been typed by hand in an earlier version."""
    row = (
        get_db()
        .execute("SELECT interests_json, excluded_topics_json FROM research_preferences WHERE id = 1")
        .fetchone()
    )
    liked, excluded = json.loads(row["interests_json"]), json.loads(row["excluded_topics_json"])
    chosen = {topic_named(name) for name in liked} - {topic_named(name) for name in excluded}
    return Interests(
        topics=[topic for topic in TOPICS if topic in chosen],
        words=[name for name in liked if topic_named(name) is None],
        excluded=excluded,
    )


def update_interests(*, topics: list[Topic], words: list[str], excluded: list[str]) -> Interests:
    # A topic that is chosen now is wanted, whatever was said about it before.
    excluded = [word for word in excluded if topic_named(word) not in topics]
    get_db().execute(
        "UPDATE research_preferences SET interests_json = ?, excluded_topics_json = ?, updated_at = ? WHERE id = 1",
        (_as_list([*topics, *words]), _as_list(excluded), _now()),
    )
    get_db().commit()
    return get_interests()


def _as_list(words: Iterable[str]) -> str:
    """Each one once, in the order they were added."""
    return json.dumps(list(dict.fromkeys(word.strip() for word in words if word.strip())), ensure_ascii=False)


class Item(Protocol):
    @property
    def title(self) -> str: ...
    @property
    def url(self) -> str: ...
    @property
    def published_at(self) -> datetime | None: ...


def save_briefing(*, topic: str, status: str, headlines: list[tuple[Source, Item, str]]) -> None:
    connection = get_db()
    with connection:
        item_ids = [_save_item(source, item, title_key) for source, item, title_key in headlines]
        connection.execute(
            "INSERT INTO research_briefings(id, topic, status, created_at, item_ids_json) VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), topic, status, datetime.now(UTC).isoformat(), json.dumps(item_ids)),
        )


def _save_item(source: Source, item: Item, title_key: str) -> str:
    connection = get_db()
    now = _now()
    connection.execute(
        "INSERT INTO research_sources(id, title, feed_url, domain, category, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
        "feed_url = excluded.feed_url, category = excluded.category, updated_at = excluded.updated_at",
        (source.id, source.title, source.feed_url, source.feed_url.split("/")[2], source.topic, now, now),
    )
    published = item.published_at.isoformat(timespec="seconds") if item.published_at else None
    row = connection.execute(
        "INSERT INTO research_items"
        "(id, source_id, normalized_url, url, title, title_key, published_at, fetched_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(source_id, normalized_url) DO UPDATE SET fetched_at = excluded.fetched_at RETURNING id",
        (str(uuid.uuid4()), source.id, item.url, item.url, item.title, title_key, published, now),
    ).fetchone()
    return str(row["id"])


def latest_items() -> list[dict[str, Any]]:
    """The headlines of the last briefing, in its order."""
    connection = get_db()
    briefing = connection.execute(
        "SELECT item_ids_json FROM research_briefings WHERE status != 'failed' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if briefing is None:
        return []
    rows = connection.execute(
        "SELECT research_items.title, research_items.url, research_sources.title AS source_title "
        "FROM json_each(?) AS chosen JOIN research_items ON research_items.id = chosen.value "
        "JOIN research_sources ON research_sources.id = research_items.source_id ORDER BY chosen.key",
        (briefing["item_ids_json"],),
    )
    return [dict(row) for row in rows]
