"""News headlines with their sources."""

from __future__ import annotations

from actions import tool
from core import research
from core.news_sources import TOPICS


@tool(
    description=(
        "Haber sitelerinden bağlantılı, tarihli güncel başlıklar getirir. Konu verilmezse kullanıcının ayarlarda "
        "seçtiği ilgi alanlarına göre seçer. Genel web araması veya sayfa içeriği kullanmaz. Kullanıcı kaynakları "
        "isterse action='sources' kullan."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": ["briefing", "sources"],
            "description": "briefing: güncel başlıklar, sources: son özetin bağlantıları",
        },
        "topic": {
            "type": "string",
            "enum": list(TOPICS),
            "description": "Yalnızca kullanıcı belirli bir konunun haberlerini istediyse ver",
        },
        "limit": {"type": "integer", "description": "Başlık sayısı, 1-10 arası"},
    },
    risk="read",
    timeout_seconds=30,
)
async def research_briefing(action: str = "briefing", topic: str = "", limit: int = 5) -> str:
    if action == "sources":
        return research.latest_sources()
    return await research.briefing(topic, limit)
