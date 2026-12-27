"""Words the user met while reading, stored only on this computer."""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
import sqlite3
import unicodedata
from collections.abc import Iterable
from typing import Any

from core.folding import fold
from core.messages import text
from memory.db import get_db

PARTS_OF_SPEECH = (
    "noun",
    "verb",
    "adjective",
    "adverb",
    "pronoun",
    "preposition",
    "conjunction",
    "interjection",
    "article",
    "numeral",
)
LIMITS = {
    "term": 120,
    "meaning": 1_000,
    "phonetic": 120,
    "sentence": 1_000,
    "translation": 1_000,
    "source": 200,
}

# Days until a word is asked again, as in Lingua; whoever knows it after the last one has learned it.
REVIEW_DAYS = (1, 3, 7, 14, 30)

# What Lingua calls the languages and columns; it recognises the file by these exact words.
LINGUA_LANGUAGES = {
    "tr": "Türkçe",
    "en": "İngilizce",
    "it": "İtalyanca",
    "es": "İspanyolca",
    "de": "Almanca",
    "fr": "Fransızca",
}
_LINGUA_PARTS = {
    "noun": "İsim",
    "verb": "Fiil",
    "adjective": "Sıfat",
    "adverb": "Zarf",
    "pronoun": "Zamir",
    "preposition": "Edat",
    "conjunction": "Bağlaç",
    "interjection": "Ünlem",
    "article": "Artikel",
    "numeral": "Sayı",
}


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def term_key(term: str) -> str:
    """Capital letters do not make another word, accents do."""
    return unicodedata.normalize("NFC", term).casefold()


def _clean(values: dict[str, str]) -> dict[str, str]:
    cleaned = {}
    for name, value in values.items():
        value = " ".join(value.split())
        if name in LIMITS:
            value = value[: LIMITS[name]].rstrip()
        elif name == "language":
            value = value.casefold()[:2] if re.fullmatch(r"[A-Za-z]{2}([-_].*)?", value) else ""
        elif name == "part_of_speech":
            value = value.casefold() if value.casefold() in PARTS_OF_SPEECH else ""
        cleaned[name] = value
    return cleaned


def get_word(word_id: int) -> dict[str, Any] | None:
    row = get_db().execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()
    return _public(row) if row else None


def _public(row: sqlite3.Row) -> dict[str, Any]:
    word = dict(row)
    del word["term_key"]
    return word


def find_term(term: str, language: str = "") -> dict[str, Any] | None:
    """The saved word; one without a language matches any language."""
    row = (
        get_db()
        .execute(
            "SELECT * FROM words WHERE term_key = ? AND (? = '' OR language IN ('', ?)) ORDER BY language = ? DESC",
            (term_key(" ".join(term.split())), language, language, language),
        )
        .fetchone()
    )
    return _public(row) if row else None


def save_word(
    term: str,
    meaning: str = "",
    *,
    language: str = "",
    part_of_speech: str = "",
    phonetic: str = "",
    sentence: str = "",
    translation: str = "",
    source: str = "",
) -> tuple[dict[str, Any], bool]:
    """Add the word, or complete the one that is already there. Returns it and whether it is new."""
    values = _clean(
        {
            "term": term,
            "meaning": meaning,
            "language": language,
            "part_of_speech": part_of_speech,
            "phonetic": phonetic,
            "sentence": sentence,
            "translation": translation,
            "source": source,
        }
    )
    if not values["term"]:
        raise ValueError(text("Kelime boş olamaz.", "The word cannot be empty."))
    known = find_term(values["term"], values["language"])
    tomorrow = _day_after(REVIEW_DAYS[0])
    db = get_db()
    if known:
        given = {name: value for name, value in values.items() if value and name != "term"}
        # Whoever looks a word up again does not know it yet.
        db.execute("UPDATE words SET stage = 0, due_on = ? WHERE id = ?", (tomorrow, known["id"]))
        db.commit()
        return update_word(known["id"], **given) or known, False
    names = ", ".join(values)
    cursor = db.execute(
        f"INSERT INTO words({names}, term_key, due_on, created_at, updated_at) "  # noqa: S608 - fixed column names
        f"VALUES ({', '.join('?' * len(values))}, ?, ?, ?, ?)",
        (*values.values(), term_key(values["term"]), tomorrow, _now(), _now()),
    )
    db.commit()
    return get_word(int(cursor.lastrowid or 0)) or {}, True


def update_word(word_id: int, **changes: str) -> dict[str, Any] | None:
    """Change only the given fields."""
    current = get_word(word_id)
    if current is None:
        return None
    allowed = {*LIMITS, "language", "part_of_speech"}
    if set(changes) - allowed:
        raise ValueError("Unknown field.")
    values = {name: current[name] for name in sorted(allowed)} | _clean(changes)
    if not values["term"]:
        raise ValueError(text("Kelime boş olamaz.", "The word cannot be empty."))
    db = get_db()
    try:
        db.execute(
            f"UPDATE words SET {', '.join(f'{name} = ?' for name in values)}, "  # noqa: S608 - fixed column names
            "term_key = ?, updated_at = ? WHERE id = ?",
            (*values.values(), term_key(values["term"]), _now(), word_id),
        )
    except sqlite3.IntegrityError as exc:
        db.rollback()
        raise ValueError(text("Bu kelime zaten kayıtlı.", "This word is already saved.")) from exc
    db.commit()
    return get_word(word_id)


def _day_after(days: int, today: dt.date | None = None) -> str:
    return ((today or dt.date.today()) + dt.timedelta(days=days)).isoformat()


def due_words(today: dt.date | None = None) -> list[dict[str, Any]]:
    """What is to be asked today, the longest waiting first. Without a meaning there is nothing to ask."""
    rows = get_db().execute(
        "SELECT * FROM words WHERE due_on <= ? AND meaning <> '' ORDER BY due_on, stage, id", (_day_after(0, today),)
    )
    return [_public(row) for row in rows]


def review_word(word_id: int, *, known: bool, today: dt.date | None = None) -> dict[str, Any] | None:
    """Ask a known word later and later, a forgotten one again tomorrow."""
    word = get_word(word_id)
    if word is None:
        return None
    if known and (word["due_on"] is None or word["due_on"] > _day_after(0, today)):
        return word  # Practised early: that says little about next week.
    stage = word["stage"] + 1 if known else 0
    due_on = _day_after(REVIEW_DAYS[stage], today) if stage < len(REVIEW_DAYS) else None
    db = get_db()
    db.execute("UPDATE words SET stage = ?, due_on = ? WHERE id = ?", (stage, due_on, word_id))
    db.commit()
    return get_word(word_id)


def delete_word(word_id: int) -> bool:
    db = get_db()
    cursor = db.execute("DELETE FROM words WHERE id = ?", (word_id,))
    db.commit()
    return cursor.rowcount > 0


def list_words(query: str = "", language: str = "") -> list[dict[str, Any]]:
    """The newest first; the search ignores accents."""
    rows = get_db().execute(
        "SELECT * FROM words WHERE ? = '' OR language = ? ORDER BY created_at DESC, id DESC", (language, language)
    )
    wanted = fold(query).split()
    words = [_public(row) for row in rows]
    return [
        word
        for word in words
        if all(part in fold(f"{word['term']} {word['meaning']} {word['sentence']}") for part in wanted)
    ]


# ── Export ──────────────────────────────────────────────────────────────


def _to_csv(rows: Iterable[Iterable[str]]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\r\n").writerows(rows)
    # Without this mark Excel shows accented letters wrongly.
    return "\ufeff" + buffer.getvalue()


def _for_spreadsheet(value: str) -> str:
    """A cell that starts like this would be run as a formula."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@")) else value


def export_table() -> str:
    fields = ("term", "language", "meaning", "part_of_speech", "phonetic", "sentence", "translation", "source")
    header = (
        text("Kelime", "Word"),
        text("Dil", "Language"),
        text("Anlamı", "Meaning"),
        text("Tür", "Type"),
        text("Okunuşu", "Pronunciation"),
        text("Cümle", "Sentence"),
        text("Cümlenin çevirisi", "Translation of the sentence"),
        text("Kaynak", "Source"),
        text("Tarih", "Date"),
    )
    rows = [[*(_for_spreadsheet(word[name]) for name in fields), word["created_at"][:10]] for word in list_words()]
    return _to_csv([header, *rows])


def export_lingua(target: str, native: str = "tr", helpers: Iterable[str] = ()) -> tuple[str, int]:
    """A file for a Lingua notebook with exactly these languages, and how many words are in it."""
    helpers = list(helpers)
    languages = [target, native, *helpers]
    if len(set(languages)) != len(languages) or set(languages) - set(LINGUA_LANGUAGES):
        raise ValueError(text("Her dili bir kez seç.", "Choose every language once."))
    target_name, native_name = LINGUA_LANGUAGES[target], LINGUA_LANGUAGES[native]
    header = [
        "Kelime",
        "Tür",
        "Seviye",
        "Okunuş",
        f"{native_name} Okunuşu",
        f"Nasıl okunur? ({native_name})",
        f"{native_name} Anlamı",
        *(LINGUA_LANGUAGES[helper] for helper in helpers),
        f"{target_name} Tanımı",
        "Eş anlamlılar",
        "Zıt anlamlılar",
        "Kelime kök ve bağları",
        "Örnek cümle",
        f"{native_name} Çevirisi",
    ]
    words = [word for word in reversed(list_words()) if word["language"] in {"", target}]
    rows = [
        [
            word["term"],
            _LINGUA_PARTS.get(word["part_of_speech"], ""),
            "",
            word["phonetic"],
            "",
            "",
            word["meaning"],
            *("" for _helper in helpers),
            "",
            "",
            "",
            "",
            word["sentence"],
            word["translation"],
        ]
        for word in words
    ]
    return _to_csv([header, *rows]), len(words)
