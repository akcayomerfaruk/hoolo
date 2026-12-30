"""Facts the user asked Hoolo to remember, and the topics they like."""

from __future__ import annotations

import asyncio
from typing import Annotated

from pydantic import Field

from api.protocol import Context, Request, RequestError, Router
from core.messages import msg
from memory.facts import delete_fact_by_id, list_facts, update_fact
from memory.research import get_preferences as get_research_preferences
from memory.research import update_preferences as update_research_preferences

facts_router = Router(error_type="memory.error")
research_router = Router(error_type="research.preferences.error")

FactId = Annotated[int, Field(gt=0)]


class FactUpdate(Request):
    fact_id: FactId
    category: str
    key: str
    value: str
    priority: int


class FactDelete(Request):
    fact_id: FactId


class ResearchUpdate(Request):
    interests: list[str]
    excluded_topics: list[str]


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


@research_router.on("research.preferences.get")
async def get_research(context: Context, data: Request) -> None:
    await context.reply(
        "research.preferences.result",
        preferences=await asyncio.to_thread(get_research_preferences),
    )


@research_router.on("research.preferences.update")
async def update_research(context: Context, data: ResearchUpdate) -> None:
    preferences = await asyncio.to_thread(
        update_research_preferences,
        interests=data.interests,
        excluded_topics=data.excluded_topics,
    )
    await context.reply("research.preferences.update.result", preferences=preferences)


router = Router().include(facts_router, research_router)
