"""Facts the user asked Hoolo to remember, and personal preferences."""

from __future__ import annotations

import asyncio
from typing import Annotated

from pydantic import Field

from api.protocol import Context, Request, RequestError, Router
from core.messages import msg
from memory.facts import clear_fact_category, delete_fact_by_id, list_facts, update_fact
from memory.personalization import get_personalization_settings, update_personalization_settings
from memory.research import get_preferences as get_research_preferences
from memory.research import update_preferences as update_research_preferences

facts_router = Router(error_type="memory.error")
personalization_router = Router(error_type="personalization.error")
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


class CategoryClear(Request):
    category: str


class PersonalizationUpdate(Request):
    proactive_enabled: bool
    quiet_start: str
    quiet_end: str
    proactive_frequency: str
    proactive_topics: list[str]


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


@facts_router.on("memory.clear_category")
async def clear_category(context: Context, data: CategoryClear) -> None:
    deleted = await asyncio.to_thread(clear_fact_category, data.category)
    await context.reply("memory.clear_category.result", category=data.category, deleted_count=deleted)
    await context.broadcast("memory.updated", action="clear_category", category=data.category)


@personalization_router.on("personalization.get")
async def get_personalization(context: Context, data: Request) -> None:
    await context.reply(
        "personalization.result",
        settings=await asyncio.to_thread(get_personalization_settings),
    )


@personalization_router.on("personalization.update")
async def update_personalization(context: Context, data: PersonalizationUpdate) -> None:
    settings = await asyncio.to_thread(
        update_personalization_settings,
        proactive_enabled=data.proactive_enabled,
        quiet_start=data.quiet_start,
        quiet_end=data.quiet_end,
        proactive_frequency=data.proactive_frequency,
        proactive_topics=data.proactive_topics,
    )
    await context.reply("personalization.update.result", settings=settings)
    await context.broadcast("personalization.updated", settings=settings)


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
    await context.broadcast("research.preferences.updated", preferences=preferences)


router = Router().include(facts_router, personalization_router, research_router)
