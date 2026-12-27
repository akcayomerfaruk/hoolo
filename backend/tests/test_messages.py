import string

import pytest

from core import messages


def test_every_message_has_both_languages_with_the_same_placeholders() -> None:
    for key in messages.catalog_keys():
        turkish, english = messages._CATALOG[key]
        assert turkish and english, key
        fields = [{name for _, name, _, _ in string.Formatter().parse(text) if name} for text in (turkish, english)]
        assert fields[0] == fields[1], key


def test_language_switch_and_fallback() -> None:
    try:
        assert messages.set_language("en") == "en"
        assert messages.msg("provider.not_ready", provider="Vosk") == "Vosk is not ready to be selected."
        assert messages.set_language("de") == "tr"
    finally:
        messages.set_language("tr")


def test_duplicate_keys_are_rejected() -> None:
    with pytest.raises(ValueError):
        messages.register({"request.invalid": ("a", "b")})
