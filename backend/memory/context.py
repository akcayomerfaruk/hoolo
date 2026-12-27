"""
memory/context.py — Prompt için hafıza seçimi ve token bütçesi yönetimi.
"""

from __future__ import annotations

from memory.facts import get_hot_facts
from memory.sessions import format_summaries_for_prompt, get_recent_summaries


def _estimate_tokens(text: str) -> int:
    """Heuristic token sayımı: len(text) // 4"""
    return len(text) // 4


def build_memory_block(
    provider_context_limit: int,
    hot_priority: int = 4,
) -> str:
    """
    HOT facts + son oturum özetlerini token bütçesine göre birleştirir.

    Bütçe:
    - HOT facts: context_limit'in %5'i
    - Özetler: context_limit'in %4'ü

    Returns:
        Hazır prompt bloğu (boşsa '')
    """
    facts_budget = int(provider_context_limit * 0.05)
    summaries_budget = int(provider_context_limit * 0.04)

    facts_block = get_hot_facts(min_priority=hot_priority, token_limit=facts_budget)

    recent_summaries = get_recent_summaries(n=2)
    summaries_block = format_summaries_for_prompt(recent_summaries, token_limit=summaries_budget)

    blocks = [b for b in (facts_block, summaries_block) if b]
    if not blocks:
        return ""

    return "\n\n".join(blocks)
