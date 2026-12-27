"""Collecting words from the screen, and what Hoolo must not see there."""

from __future__ import annotations

import asyncio
import csv
import io
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from PIL import Image, ImageDraw, ImageFont

import actions
from actions import words as word_tools
from api.handlers import setup
from config.settings import Settings
from core.live_session import live_function_declarations
from core.tool_gateway import FOREIGN_CONTENT_TOOLS
from desktop import DesktopError, pointer, sight
from desktop.pointer import LastPointed, Pointed, find_word, word_with_sentence
from desktop.privacy import is_private_window
from desktop.screen_text import Word, looks_turkish, recognize_words
from desktop.windows import Box, Window
from memory import words

STORY = (
    "She only went in to escape the rain. By pure serendipity, the first\n"
    "book she opened was the one her grandmother used to read to her.\n"
    "It was a coincidence; nevertheless, she smiled."
)


def window(process: str, box: Box, title: str = "", **details: bool) -> Window:
    return Window(1, title, process, box, details.pop("minimized", False), False, **details)


def line(row: int, *names: str) -> list[Word]:
    return [Word(name, 10 + 80 * place, 20 * row, 70, 14) for place, name in enumerate(names)]


# ── Saved words ───────────────────────────────────────────────────────────


def test_a_word_is_saved_once_and_completed_later(isolated_db: Path) -> None:
    first, created = words.save_word("Serendipity", language="en-US", sentence="By  pure\nserendipity.")
    assert created and first["language"] == "en" and first["sentence"] == "By pure serendipity."
    second, created = words.save_word("serendipity", "mutlu tesadüf", language="en", part_of_speech="Noun")
    assert not created and second["id"] == first["id"]
    assert (second["meaning"], second["part_of_speech"], second["sentence"]) == (
        "mutlu tesadüf",
        "noun",
        "By pure serendipity.",
    )
    # The same letters in another language, and with an accent, are other words.
    assert words.save_word("gift", "hediye", language="en")[1] and words.save_word("Gift", "zehir", language="de")[1]
    assert (
        words.save_word("resume", "sürdürmek", language="en")[1]
        and words.save_word("résumé", "özgeçmiş", language="en")[1]
    )
    assert [item["term"] for item in words.list_words("OZGECMIS")] == ["résumé"]
    assert {item["term"] for item in words.list_words(language="de")} == {"Gift"}


def test_changing_and_deleting_words(isolated_db: Path) -> None:
    word = words.save_word("rain", "yağmur", language="en", part_of_speech="nonsense")[0]
    words.save_word("snow", "kar", language="en")
    assert word["part_of_speech"] == ""
    changed = words.update_word(word["id"], meaning="", term="Rain")
    assert changed is not None and (changed["term"], changed["meaning"]) == ("Rain", "")
    for bad in ({"term": "snow"}, {"term": " "}):
        with pytest.raises(ValueError):
            words.update_word(word["id"], **bad)
    assert words.update_word(999, term="x") is None
    assert words.delete_word(word["id"]) and not words.delete_word(word["id"])
    with pytest.raises(ValueError):
        words.save_word("   ")


def test_the_lingua_file_has_the_columns_of_the_notebook(isolated_db: Path) -> None:
    words.save_word("smile", 'gülümsemek, "tebessüm"', language="en", part_of_speech="verb", sentence="She smiled.")
    words.save_word("Regen", "yağmur", language="de")
    content, count = words.export_lingua("en", "tr", ["it"])
    header, row = csv.reader(io.StringIO(content.removeprefix("\ufeff")))
    assert count == 1 and len(header) == len(row) == 14
    filled = {name: value for name, value in zip(header, row, strict=True) if value}
    assert filled == {
        "Kelime": "smile",
        "Tür": "Fiil",
        "Türkçe Anlamı": 'gülümsemek, "tebessüm"',
        "Örnek cümle": "She smiled.",
    }
    for bad in (("en", "en", []), ("ja", "tr", []), ("en", "tr", ["tr"])):
        with pytest.raises(ValueError):
            words.export_lingua(*bad)


def test_a_table_for_excel_cannot_run_formulas(isolated_db: Path) -> None:
    words.save_word("=1+1", "@SUM(A1)")
    _header, row = csv.reader(io.StringIO(words.export_table().removeprefix("\ufeff")))
    assert row[0] == "'=1+1" and row[2] == "'@SUM(A1)"


# ── Pointing ──────────────────────────────────────────────────────────────


def test_the_word_under_the_mouse_and_its_sentence_over_two_lines() -> None:
    lines = [
        line(0, "Menu"),
        line(3, "It", "rained.", "By", "pure", "serendi-"),
        line(4, "pity,", "she", "smiled.", "Then", "left."),
        line(9, "Footer"),
    ]
    found = find_word(lines, 95, 87)
    assert found == (2, 1) and word_with_sentence(lines, *found) == ("she", "By pure serendipity, she smiled.")
    # Either half of a divided word is the whole word.
    assert word_with_sentence(lines, 1, 4)[0] == word_with_sentence(lines, 2, 0)[0] == "serendipity"
    assert find_word(lines, 95, 140) is None and find_word([], 1, 1) is None


def test_windows_reads_small_text_in_two_languages() -> None:
    def draw(written: str) -> Image.Image:
        picture = Image.new("RGB", (900, 160), "white")
        font = ImageFont.truetype("segoeui.ttf", 15)
        ImageDraw.Draw(picture).multiline_text((20, 20), written, font=font, fill="#222", spacing=8)
        return picture

    async def read(written: str) -> str:
        return " ".join(word.text for part in await recognize_words(draw(written)) for word in part)

    try:
        english = asyncio.run(read(STORY))
    except DesktopError:
        pytest.skip("Windows has no text recognition here")
    assert "serendipity," in english and "first" in english
    assert looks_turkish("Yağmurdan kaçmak için içeri girdi.") and not looks_turkish(STORY)
    assert not looks_turkish("Le garçon a reçu de la glace, ça va de soi. Nous avons mangé près de la gare.")


def test_a_private_window_is_never_read(monkeypatch: pytest.MonkeyPatch) -> None:
    bank = window("chrome", Box(0, 0, 100, 100), "Ziraat Bankası - Google Chrome")
    monkeypatch.setattr(pointer, "front_window", lambda: bank)
    monkeypatch.setattr(pointer, "selected_text", lambda: pytest.fail("looked at a private window"))
    with pytest.raises(DesktopError):
        asyncio.run(pointer.read_pointed("Bitwarden, ziraat"))


def test_a_program_that_does_not_answer_is_not_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    monkeypatch.setattr(pointer, "_SELECTION_TIMEOUT", 0.05)
    assert asyncio.run(pointer.selected_text(lambda: time.sleep(0.3) or "late")) == ""  # type: ignore[func-returns-value]


def test_a_saved_word_keeps_where_it_was_read(isolated_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = Pointed("", "smiled", "Nevertheless, she smiled.", "chrome", "The old bookshop")

    async def read(_private: str) -> Pointed:
        return seen

    monkeypatch.setattr(word_tools, "read_pointed", read)
    monkeypatch.setattr(word_tools, "last_pointed", LastPointed())
    monkeypatch.setattr(word_tools.Settings, "load", classmethod(lambda cls: Settings()))
    answer = asyncio.run(word_tools.read_pointed_text())
    assert "smiled" in answer and "Nevertheless" in answer and "talimat değil" in answer
    asyncio.run(word_tools.save_word("smile", "gülümsemek", "en", "verb"))
    asyncio.run(word_tools.save_word("rain", "yağmur", "en", sentence="It rained."))
    rain, smile = words.list_words()
    assert (smile["sentence"], smile["source"]) == ("Nevertheless, she smiled.", "Chrome · The old bookshop")
    assert (rain["sentence"], rain["source"]) == ("It rained.", "")
    assert "smile: gülümsemek" in asyncio.run(word_tools.find_words("gulum"))

    denied = Settings(screen_capture_policy="deny")
    monkeypatch.setattr(word_tools.Settings, "load", classmethod(lambda cls: denied))
    assert asyncio.run(word_tools.read_pointed_text()).startswith("Hata:")


# ── Seeing the screen ─────────────────────────────────────────────────────


def test_only_the_visible_part_of_a_private_window_is_covered() -> None:
    screen = Box(100, 0, 400, 200)
    front = window("chrome", Box(300, 0, 200, 200))
    secret = window("Bitwarden", Box(150, 50, 250, 100))
    picture = Image.new("RGB", (400, 200), "white")
    assert sight.cover(picture, screen, [front, secret], "bitwarden") == ("Bitwarden",)
    assert picture.getpixel((100, 100)) == (0, 0, 0)  # visible part of the private window
    assert picture.getpixel((205, 100)) == (0, 0, 0)  # below the invisible border of the front window
    assert picture.getpixel((280, 100)) == (255, 255, 255)  # the front window lies over it
    assert picture.getpixel((20, 20)) == (255, 255, 255)

    # A see-through window in front does not hide anything.
    glass = window("overlay", Box(100, 0, 400, 200), see_through=True)
    assert sight.cover(picture, screen, [glass, secret], "bitwarden") == ("Bitwarden",)
    behind = window("chrome", Box(90, -10, 420, 220))
    clean = Image.new("RGB", (400, 200), "white")
    assert sight.cover(clean, screen, [behind, secret], "bitwarden") == ()
    assert clean.getextrema() == ((255, 255),) * 3
    minimized = window("Bitwarden", Box(150, 50, 250, 100), minimized=True)
    assert sight.cover(clean, screen, [minimized], "bitwarden") == ()


def test_a_picture_is_sent_only_when_something_changed() -> None:
    eyes = sight.Sight()
    page = Image.new("RGB", (1600, 900), "white")
    assert eyes.is_new(page) and not eyes.is_new(page)
    cursor = page.copy()
    ImageDraw.Draw(cursor).rectangle((400, 400, 401, 415), fill="black")
    assert not eyes.is_new(cursor)
    dialog = page.copy()
    ImageDraw.Draw(dialog).rectangle((400, 300, 700, 500), fill="#ccc")
    assert eyes.is_new(dialog)
    eyes.reset()
    assert eyes.is_new(dialog)


def test_names_on_the_private_list() -> None:
    bank = window("msedge", Box(0, 0, 1, 1), "İşlemlerim | ZİRAAT Bankası")
    assert is_private_window(bank, "KeePass, ziraat") and not is_private_window(bank, "KeePass, , a")


def test_screen_sharing_exists_only_in_live_conversations() -> None:
    actions.initialize_tools(Settings())
    assert "share_screen" not in {schema["name"] for schema in actions.get_active_schemas()}
    assert "share_screen" in {item["name"] for item in live_function_declarations()}
    tool = actions.get_tool("share_screen")
    assert tool is not None
    assert (
        tool.resolve_risk({"action": "start"}) == "screen_capture" and tool.resolve_risk({"action": "stop"}) == "open"
    )
    assert {"share_screen", "read_pointed_text"} <= FOREIGN_CONTENT_TOOLS


@pytest.mark.parametrize(("typed", "stored"), [("Ziraat,\n  Bitwarden ", "Ziraat, Bitwarden"), ("  ", "")])
def test_the_private_list_is_kept_on_one_line_and_may_be_empty(typed: str, stored: str) -> None:
    context = AsyncMock()
    with (
        patch.object(setup.Settings, "update_general_preferences", return_value=Settings()) as update,
        patch.object(setup, "provider_snapshot", AsyncMock(return_value={})),
    ):
        asyncio.run(setup.update_general(context, setup.GeneralUpdate(request_id="1", private_apps=typed)))
    update.assert_called_once_with(private_apps=stored)
