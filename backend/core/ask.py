"""One question to the user's AI, outside the conversation and without any tools.

The AI lives on the agent's own loop; features on other loops ask through here.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from core.messages import msg

TIMEOUT_SECONDS = 90

Answer = Callable[[str, str], Awaitable[str]]


class Asker:
    def __init__(self) -> None:
        self._answer: Answer | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def connect(self, answer: Answer | None, loop: asyncio.AbstractEventLoop | None) -> None:
        self._answer, self._loop = answer, loop

    async def __call__(self, prompt: str, instructions: str = "") -> str:
        """Raises ValueError with a reason that can be shown to the user."""
        if self._answer is None or self._loop is None or not self._loop.is_running():
            raise ValueError(msg("agent.not_ready"))

        async def answer(ask: Answer) -> str:
            return await ask(prompt, instructions)

        future = asyncio.run_coroutine_threadsafe(answer(self._answer), self._loop)
        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), TIMEOUT_SECONDS)
        except TimeoutError as exc:
            raise ValueError(msg("ai.unavailable")) from exc


ask = Asker()
