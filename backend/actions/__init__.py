"""
actions/__init__.py — Tool Registry ve @tool decorator.

Yeni araç eklemek:
    # actions/my_tool.py
    from actions import tool

    @tool(
        description='Aracın açıklaması',
        parameters={'param': {'type': 'string', 'description': '...'}},
    )
    async def my_tool(param: str) -> str:
        return 'Sonuç'
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from config.settings import Settings

logger = logging.getLogger(__name__)

ToolRisk = Literal["read", "open", "write", "delete", "external_read", "external_send", "screen_capture"]
ToolOutcome = Literal["completed", "failed", "timed_out", "cancelled"]
VALID_TOOL_RISKS: set[str] = {
    "read",
    "open",
    "write",
    "delete",
    "external_read",
    "external_send",
    "screen_capture",
}
APPROVAL_REQUIRED_RISKS: set[str] = {"write", "delete", "external_read", "external_send", "screen_capture"}


@dataclass
class ToolDefinition:
    """Araç tanımını ve meta verilerini saklayan veri sınıfı."""

    name: str
    fn: Callable[..., Any]
    description: str
    parameters: dict = field(default_factory=dict)
    requires_config: list[str] = field(default_factory=list)
    enabled: bool = True
    disabled_reason: str = ""
    risk: ToolRisk | Callable[[dict[str, Any]], ToolRisk] = "read"
    declared_risks: tuple[ToolRisk, ...] = ("read",)
    approval_summary: Callable[[dict[str, Any]], str] | None = None
    timeout_seconds: float = 30.0
    live_only: bool = False

    def to_llm_schema(self) -> dict:
        """Gemini ve diğer LLM servisleri ile uyumlu JSON şema tanımını üretir.

        Returns:
            dict: LLM şema formatında araç tanımı.
        """
        if isinstance(self.parameters, dict) and "type" in self.parameters and "properties" in self.parameters:
            params_schema = self.parameters
        else:
            params_schema = {
                "type": "OBJECT",
                "properties": self.parameters or {},
            }
        return {
            "name": self.name,
            "description": self.description,
            "parameters": params_schema,
        }

    def resolve_risk(self, args: dict[str, Any]) -> ToolRisk:
        resolved = self.risk(args) if callable(self.risk) else self.risk
        return resolved if resolved in VALID_TOOL_RISKS else "write"

    def summarize(self, args: dict[str, Any]) -> str:
        if self.approval_summary is not None:
            return self.approval_summary(args)
        visible = ", ".join(f"{key}={str(value)[:120]}" for key, value in args.items())
        return visible or self.description


_TOOLS: dict[str, ToolDefinition] = {}


def tool(
    description: str,
    parameters: dict | None = None,
    requires_config: list[str] | None = None,
    risk: ToolRisk | Callable[[dict[str, Any]], ToolRisk] = "read",
    declared_risks: list[ToolRisk] | None = None,
    approval_summary: Callable[[dict[str, Any]], str] | None = None,
    timeout_seconds: float = 30.0,
    live_only: bool = False,
) -> Callable:
    """Fonksiyonları sistem aracı olarak kaydetmek için decorator.

    Args:
        description (str): Aracın ne işe yaradığını açıklayan metin.
        parameters (dict, optional): Aracın kabul ettiği parametre şeması.
        requires_config (list[str], optional): Aracın çalışması için gereken ayar anahtarları.
        live_only (bool): Yalnızca canlı konuşmada anlamı olan araç.

    Returns:
        Callable: Sarmalanmış fonksiyon.
    """

    def decorator(fn: Callable) -> Callable:
        name = fn.__name__
        _TOOLS[name] = ToolDefinition(
            name=name,
            fn=fn,
            description=description,
            parameters=parameters or {},
            requires_config=requires_config or [],
            risk=risk,
            declared_risks=tuple(declared_risks or ([risk] if isinstance(risk, str) else ["read"])),
            approval_summary=approval_summary,
            timeout_seconds=max(1.0, min(float(timeout_seconds), 120.0)),
            live_only=live_only,
        )
        return fn

    return decorator


class ToolResult(str):
    """What a tool answered, for the model, together with how the call ended."""

    __slots__ = ("outcome",)
    outcome: ToolOutcome

    def __new__(cls, content: str, outcome: ToolOutcome | None = None) -> ToolResult:
        result = super().__new__(cls, content)
        # Tools report their own failures to the model with this word.
        result.outcome = outcome or ("failed" if content.startswith("Hata:") else "completed")
        return result


def _discover_tools() -> None:
    """actions/ klasörü altındaki tüm Python modüllerini dinamik olarak keşfeder ve yükler."""
    package_path = __path__
    prefix = __name__ + "."
    for _, module_name, is_pkg in pkgutil.walk_packages(package_path, prefix):
        if not is_pkg:
            try:
                importlib.import_module(module_name)
            except Exception:
                logger.exception("Araç modülü yüklenemedi: %s", module_name)


def initialize_tools(settings: Settings | None = None) -> None:
    """Tüm araçları keşfeder ve yapılandırma gereksinimlerini kontrol ederek araçları hazırlar.

    Args:
        settings (Settings, optional): Uygulama ayarları nesnesi.
    """
    _discover_tools()
    settings = settings or Settings.load()

    cfg = settings.to_dict()
    for tool_def in _TOOLS.values():
        missing: list[str] = []
        for req in tool_def.requires_config:
            val = cfg.get(req)
            if val is None or val is False or (isinstance(val, str) and not val.strip()):
                missing.append(req)

        if missing:
            tool_def.enabled = False
            tool_def.disabled_reason = f"Eksik yapılandırma anahtarları: {', '.join(missing)}"
        else:
            tool_def.enabled = True
            tool_def.disabled_reason = ""


def get_active_schemas(*, live: bool = False) -> list[dict]:
    """Aktif ve kullanılabilir durumda olan tüm araçların LLM şema listesini döner.

    Args:
        live (bool): Canlı konuşmaya özel araçları da ekler.

    Returns:
        List[dict]: Aktif araçların LLM şemaları.
    """
    return [t.to_llm_schema() for t in _TOOLS.values() if t.enabled and (live or not t.live_only)]


def get_all_tools() -> dict[str, ToolDefinition]:
    """Kayıtlı tüm araç tanımlarının bir kopyasını döner.

    Returns:
        Dict[str, ToolDefinition]: Araç adı -> ToolDefinition haritası.
    """
    return dict(_TOOLS)


def get_tool(name: str) -> ToolDefinition | None:
    return _TOOLS.get(name)


# These exist only for people who run Hoolo from the source code and set them in the .env file.
_DEVELOPER_OPTIONS = {"codex_enabled", "enable_shell_tool"}


def get_tool_catalog() -> list[dict[str, Any]]:
    """What Hoolo can do, for the settings page."""
    return [
        {
            "name": item.name,
            "description": item.description,
            "risks": list(item.declared_risks),
            "enabled": item.enabled,
            "disabled_reason": item.disabled_reason,
            "timeout_seconds": item.timeout_seconds,
        }
        for item in sorted(_TOOLS.values(), key=lambda value: value.name)
        if item.enabled or not _DEVELOPER_OPTIONS & set(item.requires_config)
    ]


async def execute(name: str, args: dict | None = None) -> ToolResult:
    """İsmi belirtilen aracı verilen parametreler ile çalıştırır.

    Args:
        name (str): Çalıştırılacak aracın adı.
        args (dict, optional): Araca iletilecek parametreler.

    Returns:
        ToolResult: Aracın çıktı metni veya hata açıklaması ve sonucu.
    """
    if args is None:
        args = {}

    if name not in _TOOLS:
        return ToolResult(f"Hata: '{name}' adında bir araç bulunamadı.")

    tool_def = _TOOLS[name]
    if not tool_def.enabled:
        return ToolResult(f"Hata: '{name}' aracı devre dışı. Neden: {tool_def.disabled_reason}")

    async def invoke() -> Any:
        if asyncio.iscoroutinefunction(tool_def.fn):
            return await tool_def.fn(**args)
        return await asyncio.to_thread(tool_def.fn, **args)

    try:
        result = await asyncio.wait_for(invoke(), timeout=tool_def.timeout_seconds)
        return result if isinstance(result, ToolResult) else ToolResult(str(result))
    except TimeoutError:
        logger.warning("Tool execution timed out: %s", name)
        return ToolResult(f"Hata: '{name}' aracı {tool_def.timeout_seconds:g} saniyede tamamlanamadı.", "timed_out")
    except Exception as exc:
        logger.exception("Tool execution failed for '%s' (argument keys: %s)", name, sorted(args))
        return ToolResult(f"Hata: '{name}' aracı beklenmedik biçimde durdu: {exc}", "failed")
