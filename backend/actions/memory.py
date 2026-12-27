"""Saves, finds and deletes the facts the user asked Hoolo to remember."""

from typing import Any

from actions import tool
from core.messages import text
from memory.facts import delete_by_match, preview_delete_by_match, search_facts, upsert_fact


def _memory_write_summary(args: dict[str, Any]) -> str:
    key, value = args.get("key", ""), str(args.get("value", ""))[:240]
    return text(f"Hafızaya kaydedilecek: {key} = {value}", f"Remember: {key} = {value}")


def _memory_delete_summary(args: dict[str, Any]) -> str:
    match_text = str(args.get("match_text", ""))
    matches = preview_delete_by_match(match_text, limit=10)
    if not matches:
        return text(f"'{match_text}' için silinecek bilgi yok.", f"Nothing to forget about '{match_text}'.")
    rendered = "; ".join(f"[{item['category']}] {item['key']}: {str(item['value'])[:120]}" for item in matches)
    return text(f"Unutulacak {len(matches)} bilgi: {rendered}", f"Forget {len(matches)} facts: {rendered}")


@tool(
    description=(
        'Yalnızca kullanıcı açıkça "bunu hatırla/kaydet" dediğinde, kullanıcı onayından sonra '
        "hassas olmayan bir bilgiyi kalıcı hafızaya kaydeder. Otomatik çıkarım için kullanma."
    ),
    parameters={
        "category": {
            "type": "string",
            "description": "identity (isim), preference (tercih), project (proje) veya note (genel not)",
        },
        "key": {
            "type": "string",
            "description": "Bilginin kısa tanımı (örn: ad, favori_renk, meslek)",
        },
        "value": {
            "type": "string",
            "description": "Kaydedilecek asıl bilgi",
        },
        "priority": {
            "type": "integer",
            "description": "Önem derecesi (1-5). Çok önemli isim/kimlik için 5, normal notlar için 2.",
        },
    },
    risk="write",
    approval_summary=_memory_write_summary,
)
async def save_memory(category: str, key: str, value: str, priority: int = 2) -> str:
    try:
        upsert_fact(category, key, value, priority, source="user_approved")
    except ValueError as exc:
        return f"Hata: Hafızaya kaydedilmedi. {exc}"
    return f"Bilgi hafızaya kaydedildi: [{category}] {key} = {value}"


@tool(
    description="Kullanıcının geçmişte kaydettiği bir bilgiyi kalıcı hafızada arar.",
    parameters={"query": {"type": "STRING", "description": "Aranacak kelime veya cümle"}},
    risk="read",
)
async def recall_memory(query: str) -> str:
    results = search_facts(query, limit=5)
    if not results:
        return "Hafızada bu konuyla ilgili bir bilgi bulunamadı."
    return "Bulunan bilgiler:\n" + "\n".join(
        f"- [{item['category']}] {item['key']}: {item['value']}" for item in results
    )


@tool(
    description="Hafızadaki bir bilgiyi siler.",
    parameters={"match_text": {"type": "STRING", "description": "Silinecek bilgiyi anlatan ifade veya anahtar kelime"}},
    risk="delete",
    approval_summary=_memory_delete_summary,
)
async def delete_memory(match_text: str) -> str:
    return delete_by_match(match_text)
