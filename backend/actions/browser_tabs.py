"""Privacy-gated control of already open browser tabs."""

from __future__ import annotations

import json

from actions import tool
from core.desktop_capabilities import desktop_capability, resolve_browser
from core.messages import text


@tool(
    description=(
        "Yalnızca kullanıcı açık tarayıcı sekmelerini görmeyi veya adı verilen sekmeye geçmeyi "
        "açıkça istediğinde kullanılır. "
        "Sekme açmaz, kapatmaz ve sayfa içeriğini okumaz."
    ),
    parameters={
        "action": {"type": "string", "description": "list | focus"},
        "browser": {"type": "string", "description": "edge | chrome"},
        "title": {"type": "string", "description": "focus için sekme başlığı veya benzersiz başlık parçası"},
    },
    risk="screen_capture",
    approval_summary=lambda _args: text(
        "Açık tarayıcı sekmelerinin başlıkları okunacak.", "Read the titles of the open browser tabs."
    ),
    timeout_seconds=12,
)
async def browser_tab_control(action: str, browser: str = "edge", title: str = "") -> str:
    found = resolve_browser(browser)
    if found is None:
        return "Hata: Yalnızca Edge ve Chrome sekmeleri destekleniyor."
    browser_id, label = found

    normalized_action = action.casefold().strip()
    if normalized_action == "list":
        result = await desktop_capability.list_browser_tabs(browser_id)
        if not result.get("ok"):
            return f"Hata: Sekmeler listelenemedi: {result.get('message', 'Güvenli otomasyon başarısız oldu.')}"
        public_tabs = [
            {
                "title": str(tab.get("title", ""))[:200],
                "selected": bool(tab.get("selected")),
                "window_title": str(tab.get("window_title", ""))[:200],
            }
            for tab in result.get("tabs", [])[:80]
        ]
        return json.dumps({"browser": label, "tabs": public_tabs}, ensure_ascii=False)

    if normalized_action == "focus":
        result = await desktop_capability.focus_browser_tab(browser_id, query=title)
        if not result.get("ok"):
            return f"Hata: Sekme öne getirilemedi: {result.get('message', 'Güvenli otomasyon başarısız oldu.')}"
        return f"{label} sekmesi öne getirildi: {result.get('title', title)}"

    return "Hata: Geçerli action değerleri list ve focus."
