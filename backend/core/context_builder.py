"""What the AI is told before every answer: the time, what it remembers and how to behave."""

from __future__ import annotations

import datetime as dt

from core.runtime_paths import resource_root
from memory import facts, sessions

STYLES = {
    "friendly": "Samimi konuş: kullanıcıya 'sen' de; sıcak, doğal ve sade ol.",
    "formal": "Resmî konuş: Türkçede kullanıcıya 'siz' diye hitap et; ölçülü ve saygılı ol, espri ve emoji kullanma.",
    "playful": (
        "Esprili konuş: kullanıcıya 'sen' de ve yeri geldiğinde kısa, zararsız bir espri yap. Doğruluk ve kısalık "
        "espriden önce gelir. Üzücü, ciddi veya acil konularda ve onay isterken espri yapma."
    ),
}

PROMPT_FILE = resource_root() / "backend" / "prompts" / "system.txt"
_DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
_MONTHS = (
    *("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran"),
    *("Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"),
)
# How much of the context the memory may take.
_FACTS_SHARE = 0.05
_SUMMARIES_SHARE = 0.04


class ContextBuilder:
    def __init__(self, context_limit: int = 100_000, style: str = "friendly") -> None:
        self.context_limit = context_limit
        self.style = style

    def build_system_prompt(self) -> str:
        blocks = (
            PROMPT_FILE.read_text(encoding="utf-8"),
            f"[KONUŞMA TARZI]\n{STYLES.get(self.style, STYLES['friendly'])}",
            facts.get_hot_facts(min_priority=4, token_limit=int(self.context_limit * _FACTS_SHARE)),
            sessions.format_summaries_for_prompt(
                sessions.get_recent_summaries(n=2), token_limit=int(self.context_limit * _SUMMARIES_SHARE)
            ),
            # Last, because a local model reads everything after the first change again.
            _current_time(),
        )
        return "\n\n".join(block.strip() for block in blocks if block.strip())


def _current_time() -> str:
    now = dt.datetime.now()
    return f"[ŞU ANKİ ZAMAN]\n{_DAYS[now.weekday()]}, {now:%d} {_MONTHS[now.month - 1]} {now.year} — {now:%H:%M}"
