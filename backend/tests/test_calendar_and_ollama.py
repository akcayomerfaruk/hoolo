from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any

import httpx
import pytest

from actions.google_calendar import add_event, delete_event, list_events
from providers.base import ProviderError
from providers.llm.ollama import OllamaProvider


class FakeCalendar:
    """The small part of the Google client that the calendar tool uses."""

    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.items = events
        self.requests: list[dict[str, Any]] = []
        self.deleted: list[str] = []
        self.inserted: list[dict[str, Any]] = []
        self._result: Any = None

    def events(self) -> FakeCalendar:
        return self

    def list(self, **request: Any) -> FakeCalendar:
        self.requests.append(request)
        self._result = {"items": self.items}
        return self

    def insert(self, *, calendarId: str, body: dict[str, Any]) -> FakeCalendar:
        self.inserted.append(body)
        self._result = body
        return self

    def delete(self, *, calendarId: str, eventId: str) -> FakeCalendar:
        self.deleted.append(eventId)
        self._result = {}
        return self

    def execute(self) -> Any:
        return self._result


def event(identifier: str, summary: str, start: str = "2030-05-01T10:00:00+03:00") -> dict[str, Any]:
    return {"id": identifier, "summary": summary, "start": {"dateTime": start}}


def test_ambiguous_delete_leaves_every_event_untouched() -> None:
    calendar = FakeCalendar([event("1", "Toplantı"), event("2", "Toplantı")])
    result = delete_event(calendar, "toplantı")
    assert calendar.deleted == []
    assert "hiçbiri silinmedi" in result


def test_delete_only_looks_at_upcoming_events_and_prefers_the_exact_name() -> None:
    calendar = FakeCalendar([event("1", "Toplantı hazırlığı"), event("2", "Toplantı")])
    delete_event(calendar, "Toplantı")
    assert calendar.deleted == ["2"]
    assert dt.datetime.fromisoformat(calendar.requests[0]["timeMin"]) <= dt.datetime.now().astimezone()


def test_today_starts_at_local_midnight() -> None:
    calendar = FakeCalendar([])
    list_events(calendar, "today")
    start = dt.datetime.fromisoformat(calendar.requests[0]["timeMin"])
    end = dt.datetime.fromisoformat(calendar.requests[0]["timeMax"])
    assert (start.hour, start.minute, start.date()) == (0, 0, dt.date.today())
    assert start.utcoffset() == dt.datetime.now().astimezone().utcoffset()
    assert end - start == dt.timedelta(days=1)


def test_added_events_carry_an_offset_and_last_an_hour() -> None:
    calendar = FakeCalendar([])
    add_event(calendar, "Diş hekimi", "2030-05-01T14:00", "")
    start, end = (dt.datetime.fromisoformat(calendar.inserted[0][key]["dateTime"]) for key in ("start", "end"))
    assert start.utcoffset() is not None
    assert end - start == dt.timedelta(hours=1)
    assert "Hata" in add_event(calendar, "Ters", "2030-05-01T14:00", "2030-05-01T13:00")


def ollama(handler: Any) -> OllamaProvider:
    return OllamaProvider("tiny", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


TOOL = {
    "name": "get_weather",
    "description": "Weather",
    "parameters": {"type": "OBJECT", "properties": {"location": {"type": "STRING"}}},
}


def test_ollama_receives_standard_tool_definitions_and_returns_calls() -> None:
    sent: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        call = {"function": {"name": "get_weather", "arguments": {"location": "Ankara"}}}
        return httpx.Response(200, json={"message": {"content": "", "tool_calls": [call]}, "eval_count": 3})

    response = asyncio.run(ollama(answer).chat("sistem", [{"role": "user", "content": "hava?"}], [TOOL]))
    definition = sent[0]["tools"][0]
    assert definition["type"] == "function"
    assert definition["function"]["parameters"] == {
        "type": "object",
        "properties": {"location": {"type": "string"}},
    }
    assert response.tool_calls[0].args == {"location": "Ankara"}


def test_models_without_tool_support_still_answer() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if "tools" in json.loads(request.content):
            return httpx.Response(400, json={"error": "tiny does not support tools"})
        return httpx.Response(200, json={"message": {"content": "Merhaba"}})

    assert asyncio.run(ollama(answer).chat("", [{"role": "user", "content": "selam"}], [TOOL])).text == "Merhaba"


@pytest.mark.parametrize(("status", "code"), [(404, "model_not_found"), (500, "service_unavailable")])
def test_ollama_failures_are_explained(status: int, code: str) -> None:
    with pytest.raises(ProviderError) as caught:
        asyncio.run(ollama(lambda request: httpx.Response(status)).chat("", [], []))
    assert caught.value.code == code
