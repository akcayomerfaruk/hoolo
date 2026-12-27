"""Runs a short list of read-only diagnostic commands when the user enables it."""

import asyncio
import subprocess
from typing import Any

from actions import ToolRisk, tool
from core.messages import text
from core.security import NETWORK_SHELL_COMMANDS
from core.security import validate_shell_command as _validate_command


def _risk(args: dict[str, Any]) -> ToolRisk:
    words = str(args.get("command", "")).split()
    return "external_send" if words and words[0].lower() in NETWORK_SHELL_COMMANDS else "read"


def _run_powershell_sync(command: str) -> str:
    cmd = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]
    try:
        process = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
            errors="replace",
        )
        stdout = process.stdout.strip()
        stderr = process.stderr.strip()

        if process.returncode == 0:
            return stdout if stdout else "Komut başarıyla çalıştırıldı (çıktı yok)."
        return f"Komut hatayla sonlandı (Kod {process.returncode}):\n{stderr if stderr else stdout}"
    except subprocess.TimeoutExpired:
        return "Hata: Komut çalıştırma süresi zaman aşımına uğradı (15 saniye)."
    except OSError as exc:
        return f"Hata: Komut başlatılamadı: {exc}"


@tool(
    description="Sınırlı ve salt-okunur sistem tanılama komutlarını çalıştırır.",
    parameters={
        "command": {
            "type": "string",
            "description": "Çalıştırılacak PowerShell komutu",
        }
    },
    requires_config=["enable_shell_tool"],
    risk=_risk,
    declared_risks=["read", "external_send"],
    approval_summary=lambda args: text(
        f"Ağa istek gönderen bir komut çalışacak: {str(args.get('command'))[:300]}",
        f"Run a command that contacts the network: {str(args.get('command'))[:300]}",
    ),
    timeout_seconds=20,
)
async def shell_run(command: str) -> str:
    if not command or not command.strip():
        return "Hata: Çalıştırılacak komut boş olamaz."

    valid, reason = _validate_command(command)
    if not valid:
        return f"Hata: {reason}"

    return await asyncio.to_thread(_run_powershell_sync, command)
