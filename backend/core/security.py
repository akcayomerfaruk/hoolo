"""Pure security-policy helpers shared by API and tools."""

from __future__ import annotations

import hmac
import ipaddress
import json
import re
from collections.abc import Mapping
from urllib.parse import urlsplit, urlunsplit

ALLOWED_SHELL_COMMANDS = {
    "get-date",
    "get-process",
    "get-service",
    "get-computerinfo",
    "get-ciminstance",
    "get-netadapter",
    "get-netipconfiguration",
    "get-volume",
    "whoami",
    "hostname",
    "ipconfig",
    "ping",
    "nslookup",
}

# Plain words only: brackets, quotes and variables would let PowerShell run more than the command.
_SHELL_ARGUMENT = re.compile(r"[\w.:*,-]+|/all", re.IGNORECASE)
# Everything else is refused, above all parameters that contact another computer.
_SHELL_PARAMETERS = {"-name", "-id", "-classname", "-driveletter", "-interfacealias", "-format", "-n", "-type"}
# These tell another computer something, so the user is asked first.
NETWORK_SHELL_COMMANDS = {"ping", "nslookup"}

HUMAN_VERIFICATION_TERMS = (
    "captcha",
    "recaptcha",
    "hcaptcha",
    "robot değilim",
    "insan doğrulama",
    "human verification",
    "mfa",
    "2fa",
    "iki faktör",
    "güvenlik kodu",
    "doğrulama kodu",
    "tek kullanımlık parola",
    "one-time password",
    "otp",
)

HUMAN_VERIFICATION_TOOLS = {"browser_tab_control", "window_control"}


def human_verification_denial(tool_name: str, args: Mapping[str, object]) -> str | None:
    """Fail closed when a UI automation request targets CAPTCHA/MFA surfaces."""
    if tool_name not in HUMAN_VERIFICATION_TOOLS:
        return None
    text = " ".join(str(value) for value in args.values() if isinstance(value, (str, int))).casefold()
    if any(re.search(rf"\b{re.escape(term)}", text) for term in HUMAN_VERIFICATION_TERMS):
        return (
            "İnsan doğrulaması gerekli: Hoolo CAPTCHA, MFA veya tek kullanımlık güvenlik "
            "kodlarını çözmez ve geçmez. Bu adımı bilgisayardan tamamlayın."
        )
    return None


def valid_bearer_token(authorization: str | None, expected_token: str) -> bool:
    """Authorization header içindeki Bearer token'ı timing-safe doğrular."""
    if not expected_token or not authorization or not authorization.startswith("Bearer "):
        return False
    supplied = authorization.removeprefix("Bearer ")
    return bool(supplied) and hmac.compare_digest(supplied, expected_token)


def valid_auth_message(raw: str, expected_token: str, max_size: int = 16_384) -> bool:
    if not expected_token or len(raw) > max_size:
        return False
    try:
        message = json.loads(raw)
        supplied = message.get("payload", {}).get("token", "")
    except (json.JSONDecodeError, AttributeError):
        return False
    return (
        message.get("type") == "auth"
        and isinstance(supplied, str)
        and bool(supplied)
        and hmac.compare_digest(supplied, expected_token)
    )


def validate_shell_command(command: str) -> tuple[bool, str]:
    cleaned = command.strip()
    if not cleaned:
        return False, "Komut boş olamaz."
    if len(cleaned) > 300:
        return False, "Komut çok uzun."
    executable, *arguments = cleaned.split(" ")
    executable = executable.lower()
    if executable not in ALLOWED_SHELL_COMMANDS:
        return False, f"'{executable}' güvenli komut listesinde değil."
    for argument in filter(None, arguments):
        if not _SHELL_ARGUMENT.fullmatch(argument):
            return False, "Komut yalnızca sade sözcükler içerebilir; zincirleme ve ifadeler çalıştırılmaz."
        if argument.startswith("-") and argument.lower() not in _SHELL_PARAMETERS:
            return False, f"'{argument}' parametresine izin verilmiyor."
    return True, ""


def validate_external_url(value: str) -> tuple[bool, str, str]:
    """Allow only public HTTP(S) URLs with an explicit, credential-free host."""
    candidate = value.strip()
    if not candidate:
        return False, "URL boş olamaz.", ""
    if len(candidate) > 2048:
        return False, "URL çok uzun.", ""
    if "://" not in candidate:
        candidate = "https://" + candidate
    try:
        parsed = urlsplit(candidate)
        host = parsed.hostname
        if parsed.scheme not in {"http", "https"}:
            return False, "Yalnızca HTTP ve HTTPS bağlantıları açılabilir.", ""
        if not host or parsed.username or parsed.password:
            return False, "URL geçerli ve kimlik bilgisi içermeyen bir alan adı kullanmalıdır.", ""
        normalized_host = host.rstrip(".").casefold()
        if normalized_host == "localhost" or normalized_host.endswith(".localhost"):
            return False, "Yerel adresler tarayıcı aracıyla açılamaz.", ""
        try:
            address = ipaddress.ip_address(normalized_host)
        except ValueError:
            if "." not in normalized_host:
                return False, "Tam bir alan adı gerekli.", ""
            normalized_host = normalized_host.encode("idna").decode("ascii")
        else:
            if not address.is_global:
                return False, "Özel veya yerel ağ adresleri açılamaz.", ""
        port = f":{parsed.port}" if parsed.port else ""
        netloc = f"{normalized_host}{port}"
        return True, "", urlunsplit((parsed.scheme, netloc, parsed.path or "/", parsed.query, ""))
    except (UnicodeError, ValueError):
        return False, "URL ayrıştırılamadı.", ""
