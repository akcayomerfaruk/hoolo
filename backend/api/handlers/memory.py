"""Facts the user asked Hoolo to remember, and the topics they like."""

from __future__ import annotations

import asyncio
from typing import Annotated

from pydantic import Field

from api.protocol import Context, Request, RequestError, Router
from core.messages import msg
from core.news_sources import Topic
from memory.facts import delete_fact_by_id, list_facts, update_fact
from memory.research import get_interests, update_interests

facts_router = Router(error_type="memory.error")
interests_router = Router(error_type="interests.error")

FactId = Annotated[int, Field(gt=0)]


class FactUpdate(Request):
    fact_id: FactId
    category: str
    key: str
    value: str
    priority: int


class FactDelete(Request):
    fact_id: FactId


Word = Annotated[str, Field(min_length=1, max_length=80)]


class InterestsUpdate(Request):
    topics: list[Topic]
    words: Annotated[list[Word], Field(max_length=50)]
    excluded: Annotated[list[Word], Field(max_length=50)]


@facts_router.on("memory.list")
async def list_memories(context: Context, data: Request) -> None:
    await context.reply("memory.list.result", facts=await asyncio.to_thread(list_facts, limit=500))


@facts_router.on("memory.update")
async def update_memory(context: Context, data: FactUpdate) -> None:
    fact = await asyncio.to_thread(
        update_fact,
        data.fact_id,
        category=data.category,
        key=data.key,
        value=data.value,
        priority=data.priority,
    )
    if fact is None:
        raise RequestError(msg("memory.not_found"))
    await context.reply("memory.update.result", fact=fact)
    await context.broadcast("memory.updated", action="update", fact=fact)


@facts_router.on("memory.delete")
async def delete_memory(context: Context, data: FactDelete) -> None:
    if not await asyncio.to_thread(delete_fact_by_id, data.fact_id):
        raise RequestError(msg("memory.not_found"))
    await context.reply("memory.delete.result", fact_id=data.fact_id)
    await context.broadcast("memory.updated", action="delete", fact_id=data.fact_id)


@interests_router.on("interests.get")
async def send_interests(context: Context, data: Request) -> None:
    interests = await asyncio.to_thread(get_interests)
    await context.reply("interests.get.result", interests=interests.as_dict())


@interests_router.on("interests.update")
async def save_interests(context: Context, data: InterestsUpdate) -> None:
    interests = await asyncio.to_thread(update_interests, topics=data.topics, words=data.words, excluded=data.excluded)
    await context.reply("interests.update.result", interests=interests.as_dict())


router = Router().include(facts_router, interests_router)
