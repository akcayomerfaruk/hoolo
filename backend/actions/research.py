"""Source-backed local research tool."""

from actions import tool
from core.research import research_service


@tool(
    description=(
        "Seçili teknoloji RSS kaynaklarından bağlantılı, tarihli başlıklar getirir. Genel web araması veya sayfa "
        "içeriği kullanmaz. Kullanıcı kaynakları isterse action='sources' kullan."
    ),
    parameters={
        "action": {
            "type": "string",
            "enum": ["briefing", "sources"],
            "description": "briefing: güncel başlıklar, sources: son özetin bağlantıları",
        },
        "topic": {"type": "string", "enum": ["technology"], "description": "Şimdilik yalnızca technology"},
        "limit": {"type": "integer", "description": "Başlık sayısı, 1-10 arası"},
    },
    risk="read",
    timeout_seconds=30,
)
async def research_briefing(action: str = "briefing", topic: str = "technology", limit: int = 5) -> str:
    if action == "sources":
        return research_service.latest_sources(topic=topic)
    if action != "briefing":
        return "Araştırma eylemi geçersiz."
    return await research_service.briefing(topic=topic, limit=limit)
