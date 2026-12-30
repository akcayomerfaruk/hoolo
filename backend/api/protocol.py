"""Typed request routing for the local WebSocket protocol.

Every request type is registered with a model that describes its payload. Handlers
receive validated data, answer through ``Context.reply`` and raise ``RequestError``
for expected failures. An unexpected exception only fails its own request.

The requests of one window are handled in the order they were sent. A route that can
take long and changes nothing the next request depends on is registered with
``slow=True`` and runs beside the others.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, TypeVar

from fastapi import WebSocket
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from api.connection import manager
from core.messages import msg

logger = logging.getLogger(__name__)

Identifier = Annotated[str, Field(min_length=1, max_length=100)]


class Payload(BaseModel):
    """Base for payloads that do not expect a correlated answer."""

    model_config = ConfigDict(strict=True, extra="ignore", frozen=True)


class Request(Payload):
    """Base for payloads whose answer is matched by ``request_id``."""

    request_id: Identifier


PayloadT = TypeVar("PayloadT", bound=Payload)


class RequestError(Exception):
    """An expected failure whose message can be shown to the user."""


@dataclass(frozen=True)
class Context:
    websocket: WebSocket
    correlation: dict[str, Any]

    async def reply(self, message_type: str, **payload: Any) -> None:
        await manager.send(
            self.websocket,
            {"type": message_type, "payload": {**self.correlation, **payload}},
        )

    async def broadcast(self, message_type: str, **payload: Any) -> None:
        await manager.broadcast({"type": message_type, "payload": payload})


Handler = Callable[[Context, Any], Awaitable[None]]


@dataclass(frozen=True)
class Route:
    message_type: str
    model: type[Payload]
    handler: Handler
    error_type: str
    correlate: tuple[str, ...]
    slow: bool


class Router:
    """Collects the request types of one feature."""

    def __init__(self, error_type: str = "protocol.error") -> None:
        self._error_type = error_type
        self.routes: dict[str, Route] = {}

    def on(
        self,
        message_type: str,
        *,
        error_type: str | None = None,
        correlate: tuple[str, ...] = ("request_id",),
        slow: bool = False,
    ) -> Callable[[Callable[[Context, PayloadT], Awaitable[None]]], Callable[[Context, PayloadT], Awaitable[None]]]:
        def register(
            handler: Callable[[Context, PayloadT], Awaitable[None]],
        ) -> Callable[[Context, PayloadT], Awaitable[None]]:
            if message_type in self.routes:
                raise ValueError(f"Request type is already registered: {message_type}")
            model = handler.__annotations__["data"]
            self.routes[message_type] = Route(
                message_type=message_type,
                model=_resolve_model(handler, model),
                handler=handler,
                error_type=error_type or self._error_type,
                correlate=correlate,
                slow=slow,
            )
            return handler

        return register

    def include(self, *routers: Router) -> Router:
        for router in routers:
            duplicates = self.routes.keys() & router.routes.keys()
            if duplicates:
                raise ValueError(f"Request types are already registered: {sorted(duplicates)}")
            self.routes.update(router.routes)
        return self

    async def dispatch(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        message_type = message.get("type")
        payload = message.get("payload") or {}
        route = self.routes.get(message_type) if isinstance(message_type, str) else None
        if route is None:
            await _protocol_error(websocket, f"Unknown message type: {str(message_type)[:80]}")
            return
        if not isinstance(payload, dict):
            await _protocol_error(websocket, "Payload must be an object")
            return

        correlation = {key: payload.get(key) for key in route.correlate}
        try:
            data = route.model.model_validate(payload)
        except ValidationError as exc:
            fields = {str(error["loc"][0]) for error in exc.errors() if error["loc"]}
            logger.warning("Rejected %s: invalid fields %s", message_type, sorted(fields))
            if "request_id" in fields:
                await _protocol_error(websocket, f"{message_type} requires a valid request_id")
                return
            await _fail(websocket, route, correlation, msg("request.invalid"))
            return

        answer = _answer(route, Context(websocket, correlation), data)
        if route.slow:
            manager.spawn(answer)
        else:
            await answer


async def _answer(route: Route, context: Context, data: Payload) -> None:
    try:
        await route.handler(context, data)
    except (RequestError, ValueError) as exc:
        await _fail(context.websocket, route, context.correlation, str(exc))
    except OSError as exc:
        logger.warning("%s failed: %s", route.message_type, exc)
        await _fail(context.websocket, route, context.correlation, str(exc) or msg("request.failed"))
    except Exception:
        logger.exception("Unexpected failure while handling %s", route.message_type)
        await _fail(context.websocket, route, context.correlation, msg("request.failed"))


def _resolve_model(handler: Callable[..., Any], annotation: Any) -> type[Payload]:
    model = handler.__globals__.get(annotation) if isinstance(annotation, str) else annotation
    if not (isinstance(model, type) and issubclass(model, Payload)):
        raise TypeError(f"{handler.__name__} must annotate 'data' with a payload model")
    return model


async def _fail(websocket: WebSocket, route: Route, correlation: dict[str, Any], message: str) -> None:
    await manager.send(
        websocket,
        {"type": route.error_type, "payload": {**correlation, "message": message}},
    )


async def _protocol_error(websocket: WebSocket, message: str) -> None:
    await manager.send(websocket, {"type": "protocol.error", "payload": {"message": message}})
