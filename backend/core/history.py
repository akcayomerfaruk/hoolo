"""What was said in a conversation so far, cut to what the model can keep in mind."""

from __future__ import annotations

from typing import Any

# About three characters are a token. The rest of the model's memory is for the tools and the answer.
_CHARACTERS_PER_TOKEN = 1.5
_MAX_CHARACTERS = 900_000
_MAX_TURNS = 40
# A document leaves room for questions about it.
_DOCUMENT_SHARE = 2 / 3


class History:
    """One turn is a question with everything that followed it. Turns are only forgotten as a whole."""

    def __init__(self) -> None:
        self._turns: list[list[dict[str, Any]]] = []

    @property
    def messages(self) -> list[dict[str, Any]]:
        return [message for turn in self._turns for message in turn]

    def restore(self, messages: list[dict[str, Any]]) -> None:
        """Continue from saved messages; old tool calls are not repeated."""
        self._turns = []
        for message in messages:
            if message["role"] not in {"user", "assistant"} or not message["content"]:
                continue
            if message["role"] == "user" or not self._turns:
                self._turns.append([])
            self._turns[-1].append({"role": message["role"], "content": message["content"]})

    def ask(self, question: str, context_limit: int) -> None:
        """Start a turn. The oldest ones go, so a long conversation neither slows down nor overflows."""
        self._turns.append([{"role": "user", "content": question}])
        room = _room(context_limit)
        kept = 0
        for turn in reversed(self._turns[-_MAX_TURNS:]):
            room -= sum(len(message["content"]) for message in turn)
            if kept and room < 0:
                break
            kept += 1
        del self._turns[:-kept]

    def add(self, role: str, content: str) -> None:
        self._turns[-1].append({"role": role, "content": content})


def document_room(context_limit: int) -> int:
    """How many characters of its documents a question may carry."""
    return int(_room(context_limit) * _DOCUMENT_SHARE)


def _room(context_limit: int) -> int:
    return int(min(context_limit * _CHARACTERS_PER_TOKEN, _MAX_CHARACTERS))
