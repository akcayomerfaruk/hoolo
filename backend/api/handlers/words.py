"""The words the user collects while reading."""

from __future__ import annotations

import asyncio
import datetime as dt
from typing import Annotated, Literal

from pydantic import Field

from api.protocol import Context, Request, RequestError, Router
from core.messages import msg, text
from memory import words

router = Router(error_type="words.error")

LanguageCode = Annotated[str, Field(pattern=r"^([a-z]{2})?$")]
Short = Annotated[str, Field(max_length=200)]
Long = Annotated[str, Field(max_length=1_000)]
WordId = Annotated[int, Field(gt=0)]


class WordCreate(Request):
    term: Short
    meaning: Long = ""
    language: LanguageCode = ""
    part_of_speech: Short = ""
    phonetic: Short = ""
    sentence: Long = ""
    translation: Long = ""
    source: Short = ""


class WordUpdate(Request):
    word_id: WordId
    term: Short | None = None
    meaning: Long | None = None
    language: LanguageCode | None = None
    part_of_speech: Short | None = None
    phonetic: Short | None = None
    sentence: Long | None = None
    translation: Long | None = None


class WordTarget(Request):
    word_id: WordId


class WordReview(WordTarget):
    known: bool


class WordExport(Request):
    format: Literal["table", "lingua"]
    target: LanguageCode = "en"
    native: LanguageCode = "tr"
    helpers: Annotated[list[LanguageCode], Field(max_length=3)] = Field(default_factory=list)


@router.on("words.list")
async def list_all(context: Context, data: Request) -> None:
    await context.reply("words.list.result", words=await asyncio.to_thread(words.list_words))


@router.on("words.create")
async def create(context: Context, data: WordCreate) -> None:
    values = data.model_dump(exclude={"request_id"})
    word, created = await asyncio.to_thread(lambda: words.save_word(**values))
    await context.reply("words.create.result", word=word, created=created)
    await context.broadcast("words.changed", word_id=word["id"])


@router.on("words.update")
async def update(context: Context, data: WordUpdate) -> None:
    changes = data.model_dump(exclude={"request_id", "word_id"}, exclude_none=True)
    word = await asyncio.to_thread(lambda: words.update_word(data.word_id, **changes))
    if word is None:
        raise RequestError(msg("word.not_found"))
    await context.reply("words.update.result", word=word)
    await context.broadcast("words.changed", word_id=word["id"])


@router.on("words.delete")
async def delete(context: Context, data: WordTarget) -> None:
    if not await asyncio.to_thread(words.delete_word, data.word_id):
        raise RequestError(msg("word.not_found"))
    await context.reply("words.delete.result", word_id=data.word_id)
    await context.broadcast("words.changed", word_id=data.word_id)


@router.on("words.review")
async def review(context: Context, data: WordReview) -> None:
    word = await asyncio.to_thread(lambda: words.review_word(data.word_id, known=data.known))
    if word is None:
        raise RequestError(msg("word.not_found"))
    await context.reply("words.review.result", word=word)
    await context.broadcast("words.changed", word_id=word["id"], reason="review")


@router.on("words.export")
async def export(context: Context, data: WordExport) -> None:
    name = text("Kelimelerim", "My words")
    if data.format == "lingua":
        content, count = await asyncio.to_thread(words.export_lingua, data.target, data.native, data.helpers)
        name = f"{name} Lingua {data.target}"
    else:
        content = await asyncio.to_thread(words.export_table)
        count = len(await asyncio.to_thread(words.list_words))
    if not count:
        raise RequestError(msg("word.nothing_to_export"))
    filename = f"{name} {dt.date.today().isoformat()}.csv"
    await context.reply("words.export.result", filename=filename, content=content, count=count)
