"""What Hoolo may do by itself on the user's screen, what it asks about first, and what it leaves to the user."""

from __future__ import annotations

import re

from core.folding import fold

# Pressed without asking. Nothing here sends, deletes or saves, and nothing reaches another program.
FREE_KEYS = {
    *("tab", "shift+tab", "backspace", "home", "end", "pageup", "pagedown", "left", "up", "right", "down"),
    *("ctrl+a", "ctrl+c", "ctrl+f", "ctrl+z", "ctrl+y", "ctrl+home", "ctrl+end", "f3", "f5"),
}
# These may press the focused button, send a message or change a file.
CAREFUL_KEYS = {"enter", "space", "delete", "ctrl+s"}


def _any(*words: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{'|'.join(words)})\b")


# All patterns are compared with folded text: lower case and without Turkish letters.
_PAYING = _any(
    *(r"satin al\w*", r"hemen al", r"ode", r"odeme\w*", r"siparis\w* (?:ver|onayla|tamamla)\w*", r"sepeti onayla"),
    *(r"bagis yap\w*", r"para (?:gonder|yatir|cek)\w*", "havale", "eft", r"abone(?:lik)? ol\w*", r"abonelig\w* baslat"),
    *("buy", "buy now", "pay", "pay now", "payment", "checkout", "purchase", r"place (?:your )?order", "donate"),
    *("send money", "subscribe", "transfer"),
)
_CONSEQUENCES = _any(
    *(r"gonder(?!il)\w*", "yanitla", "paylas", "yayinla", r"sil(?:in|iniz|me|mek)?", "kaldir", "bosalt", "at"),
    *("onayla", r"kabul(?: et\w*)?", r"izin ver\w*", r"kaydol\w*", r"uye ol\w*", r"oturum\w* (?:ac|kapat)\w*"),
    *(r"giris yap\w*", "yukle", "indir", "kur", r"kaydet(?:me)?", "degistir", "uygula", "sifirla", "bicimlendir"),
    *("evet", "tamam", "bitir", "send", "reply", "share", "publish", "post", "tweet", "delete", "remove", "discard"),
    *("erase", "empty", "confirm", "submit", "accept", "agree", "allow", r"sign (?:up|in|out)", r"log (?:in|out)"),
    *("register", "install", "uninstall", "download", "upload", "save", "apply", "reset", "format", "replace"),
    *("overwrite", "yes", "ok", "finish", "join", "leave", "call", "katil", "ayril"),
)
_VERIFICATION = _any(
    *("captcha", "recaptcha", "hcaptcha", r"robot degil\w*", "insan dogrulama", "human verification", "2fa", "mfa"),
    *("not a robot", r"iki (?:faktorlu|adimli) dogrulama", r"dogrulama kod\w*", r"guvenlik kod\w*", "otp"),
    *("tek kullanimlik (?:sifre|parola|kod)", "one-time (?:password|code)", "verification code", "two-factor"),
)
_CARD = _any(
    *(r"kart numara\w*", "card number", "cvv", "cvv2", "cvc", r"son kullanma tarihi", "expiry date", "expiration date"),
    *(r"kredi karti bilgi\w*", "credit card details"),
)
_PROGRAM_FILE = re.compile(r"\.(?:exe|msi|bat|cmd|ps1|vbs|js|jar|scr|lnk|reg|com|url|appref-ms)\b")
_COMMAND_LINE = _any(r"terminal\w*", "powershell", "komut istemi", "command prompt", "konsol", "console")
_ADDRESS = _any("ara", r"arama\w*", r"adres\w*", r"search\w*", r"address\w*", "find", "bul", "filter", "filtre")
_DIGITS = re.compile(r"(?:\d[ -]?){13,19}")


def is_paying(label: str) -> bool:
    return bool(_PAYING.search(fold(label)))


def has_consequences(label: str) -> bool:
    """Sending, deleting, saving, agreeing: the user is asked before each of them."""
    return bool(_CONSEQUENCES.search(fold(label)) or _PROGRAM_FILE.search(fold(label)))


def is_command_line(label: str) -> bool:
    return bool(_COMMAND_LINE.search(fold(label)))


def is_search_box(label: str) -> bool:
    return bool(_ADDRESS.search(fold(label)))


def needs_the_user(screen: str) -> bool:
    """Proof of being human, one-time codes and card details are never Hoolo's business."""
    folded = fold(screen)
    return bool(_VERIFICATION.search(folded) or _CARD.search(folded))


def is_secret_text(written: str) -> bool:
    """A card number, recognised by its check digit."""
    for found in _DIGITS.findall(written):
        digits = [int(character) for character in found if character.isdigit()][::-1]
        total = sum(digits[::2]) + sum(value * 2 - 9 if value > 4 else value * 2 for value in digits[1::2])
        if total and total % 10 == 0:
            return True
    return False


def runs_code(written: str) -> bool:
    """An address that carries out what follows instead of opening a page."""
    return bool(re.match(r"\s*(?:javascript|data|vbscript|file|shell|ms-[\w-]+):", written, re.IGNORECASE))
