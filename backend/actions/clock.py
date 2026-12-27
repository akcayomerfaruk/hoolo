"""Windows Clock integration through verified UI Automation selectors."""

from __future__ import annotations

from typing import Any

from actions import tool
from core.desktop_capabilities import desktop_capability
from core.messages import text


def _clock_summary(args: dict[str, Any]) -> str:
    time = f"{int(args.get('hour', 7)):02d}:{int(args.get('minute', 0)):02d}"
    label = str(args.get("label") or text("Hoolo alarmı", "Hoolo alarm"))[:80]
    return text(
        f"Windows Saat uygulamasında {time} için '{label}' alarmı kurulacak.",
        f"Set the alarm '{label}' for {time} in the Windows Clock app.",
    )


@tool(
    description=(
        "Windows Saat uygulamasında alarm oluşturur. Kullanıcı alarm istediğinde varsayılan olarak bu aracı kullan. "
        "Saat veya tekrar bilgisi belirsizse önce sor; yazmadan önce kullanıcı onayı gerekir."
    ),
    parameters={
        "hour": {"type": "integer", "description": "24 saat biçiminde saat, 0-23"},
        "minute": {"type": "integer", "description": "Dakika, 0-59"},
        "label": {"type": "string", "description": "Alarm başlığı"},
        "repeat_days": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "Boşsa tek seferlik; aksi halde Pazartesi-Pazar gün adları",
        },
    },
    risk="write",
    approval_summary=_clock_summary,
    timeout_seconds=18,
)
async def windows_clock_alarm(
    hour: int, minute: int = 0, label: str = "Hoolo alarmı", repeat_days: list[str] | None = None
) -> str:
    result = await desktop_capability.create_clock_alarm(hour=hour, minute=minute, label=label, repeat_days=repeat_days)
    if not result.get("ok"):
        return f"Hata: {result.get('message', 'Saat uygulamasında alarm oluşturulamadı.')}"
    if result.get("code") == "already_exists":
        return f"Windows Saat uygulamasında {hour:02d}:{minute:02d} için aynı alarm zaten var."
    return f"Windows Saat uygulamasında alarm oluşturuldu: {hour:02d}:{minute:02d} — {label.strip()}"


@tool(
    description="Windows Saat uygulamasındaki mevcut alarmları salt okunur olarak listeler.",
    parameters={},
    risk="read",
    timeout_seconds=45,
)
async def list_windows_clock_alarms() -> str:
    result = await desktop_capability.list_clock_alarms()
    if not result.get("ok"):
        return f"Hata: {result.get('message', 'Windows Saat alarmları okunamadı.')}"
    alarms = result.get("alarms") if isinstance(result.get("alarms"), list) else []
    if not alarms:
        return "Windows Saat uygulamasında alarm yok."
    return "\n".join(f"{item.get('label', 'Adsız alarm')} — {item.get('accessibility_summary', '')}" for item in alarms)


@tool(
    description="Windows Saat alarmını adıyla siler veya açıp kapatır.",
    parameters={"action": {"type": "STRING", "enum": ["delete", "toggle"]}, "label": {"type": "STRING"}},
    risk="delete",
    declared_risks=["write", "delete"],
    timeout_seconds=18,
)
async def manage_windows_clock_alarm(action: str, label: str) -> str:
    result = await (
        desktop_capability.delete_clock_alarm(label=label)
        if action == "delete"
        else desktop_capability.toggle_clock_alarm(label=label)
        if action == "toggle"
        else _invalid_alarm_action()
    )
    if not result.get("ok"):
        return f"Hata: {result.get('message', 'Windows Saat alarmı değiştirilemedi.')}"
    return "Windows Saat alarmı silindi." if action == "delete" else "Windows Saat alarmı aç/kapatıldı."


async def _invalid_alarm_action() -> dict[str, Any]:
    return {"ok": False, "message": "Geçersiz alarm eylemi."}
