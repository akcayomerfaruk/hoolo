"""
core/context_builder.py — Token-aware sistem prompt inşası.

Token bütçesine göre sistem promptu, HOT hafıza (yüksek öncelikli bilgiler),
son oturum özetleri ve tarih/saat bilgisini birleştirir.
"""

from __future__ import annotations

import datetime
from typing import Any

from core.runtime_paths import resource_root
from memory.facts import FactsManager
from memory.sessions import SessionManager

STYLES = {
    "friendly": "Samimi konuş: kullanıcıya 'sen' de; sıcak, doğal ve sade ol.",
    "formal": "Resmî konuş: Türkçede kullanıcıya 'siz' diye hitap et; ölçülü ve saygılı ol, espri ve emoji kullanma.",
    "playful": (
        "Esprili konuş: kullanıcıya 'sen' de ve yeri geldiğinde kısa, zararsız bir espri yap. Doğruluk ve kısalık "
        "espriden önce gelir. Üzücü, ciddi veya acil konularda ve onay isterken espri yapma."
    ),
}

PROMPTS_DIR = resource_root() / "backend" / "prompts"


class ContextBuilder:
    """Token bütçeli sistem prompt inşasını yöneten sınıf."""

    def __init__(self, context_limit: int = 100_000, style: str = "friendly") -> None:
        """
        ContextBuilder örneği oluşturur.

        Args:
            context_limit: LLM sağlayıcısının maksimum token limiti.
            style: Kullanıcının seçtiği konuşma tarzı (`STYLES`).
        """
        self.context_limit = context_limit
        self.style = style

    def build_system_prompt(self, tool_schemas: list[dict[str, Any]] | None = None) -> str:
        """
        Token bütçesine uygun şekilde sistem promptunu oluşturur.

        Sırasıyla birleştirilen bileşenler:
        1. Tarih/saat bloğu
        2. HOT hafıza (priority >= 4)
        3. Son 2 oturum özeti
        4. Sistem prompt dosyası (prompts/system.txt)

        Args:
            tool_schemas: Kullanılabilir araçların LLM şema listesi.

        Returns:
            str: Birleştirilmiş ve bütçelenmiş sistem prompt metni.
        """
        # Bütçe dağılımı:
        # - HOT facts: context_limit'in %5'i
        # - Özetler: context_limit'in %4'ü
        hot_facts_budget = int(self.context_limit * 0.05)
        summaries_budget = int(self.context_limit * 0.04)

        blocks: list[str] = []

        # 1. Tarih / Saat Bloğu
        blocks.append(self._datetime_block())

        # 2. HOT Hafıza (priority >= 4)
        hot_facts = FactsManager.get_hot_facts(min_priority=4, token_limit=hot_facts_budget)
        if hot_facts and hot_facts.strip():
            blocks.append(hot_facts.strip())

        # 3. Son 2 Oturum Özeti
        recent_summaries = SessionManager.get_recent_summaries(n=2)
        summaries_block = SessionManager.format_summaries_for_prompt(recent_summaries, token_limit=summaries_budget)
        if summaries_block and summaries_block.strip():
            blocks.append(summaries_block.strip())

        # 4. Sistem Prompt Dosyası
        base_prompt = self._load_base_prompt()
        if base_prompt and base_prompt.strip():
            blocks.append(base_prompt.strip())

        blocks.append(f"[KONUŞMA TARZI]\n{STYLES.get(self.style, STYLES['friendly'])}")

        return "\n\n".join(blocks)

    def _load_base_prompt(self) -> str:
        """prompts/system.txt dosyasını okur, yoksa varsayılan prompt döner."""
        path = PROMPTS_DIR / "system.txt"
        try:
            return path.read_text(encoding="utf-8")
        except (FileNotFoundError, OSError):
            return "Sen Hoolo'sun — kişisel AI asistanı. Türkçe konuş."

    def _datetime_block(self) -> str:
        """Şu anki tarih ve saat bilgisini içeren bir metin bloğu üretir."""
        days = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
        months = [
            "Ocak",
            "Şubat",
            "Mart",
            "Nisan",
            "Mayıs",
            "Haziran",
            "Temmuz",
            "Ağustos",
            "Eylül",
            "Ekim",
            "Kasım",
            "Aralık",
        ]
        now = datetime.datetime.now()
        day_name = days[now.weekday()]
        month_name = months[now.month - 1]
        formatted_date = f"{day_name}, {now.day:02d} {month_name} {now.year} — {now.hour:02d}:{now.minute:02d}"
        return f"[ŞU ANKİ ZAMAN]\n{formatted_date}"

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """
        Metindeki yaklaşık token sayısını hesaplar.

        Args:
            text: Ölçülecek metin.

        Returns:
            int: Tahmini token sayısı.
        """
        return len(text) // 4
