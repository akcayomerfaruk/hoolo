from __future__ import annotations

import asyncio
import io
import os
import zipfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest

import memory.db as database
from core import version
from core.context_builder import ContextBuilder
from core.session import Session
from core.voice import VoiceController
from documents.library import DocumentLibrary, with_documents
from documents.reader import DocumentError, read_document
from memory import maintenance, sessions
from memory.db import get_db, init_db
from memory.notes import create_note, list_notes
from providers.base import LLMResponse
from tests.support.providers import RecordingTTS, ScriptedLLM

WORD = '<w:document xmlns:w="w"><w:body>{}</w:body></w:document>'


def office(path: Path, files: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def simple_pdf(path: Path, words: str) -> Path:
    """The smallest PDF with one line of text."""
    stream = f"BT /F1 24 Tf 72 700 Td ({words}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for number, item in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (number, item))
    start = out.tell()
    out.write(b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % offset for offset in offsets))
    out.write(b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % start)
    path.write_bytes(out.getvalue())
    return path


def test_common_documents_are_read(tmp_path: Path) -> None:
    word = office(
        tmp_path / "a.docx",
        {
            "word/document.xml": WORD.format(
                "<w:p><w:r><w:t>Mer</w:t><w:t>haba</w:t></w:r></w:p><w:p><w:t>dünya</w:t></w:p>"
            )
        },
    )
    sheet = office(
        tmp_path / "b.xlsx",
        {
            "xl/sharedStrings.xml": '<sst xmlns="s"><si><t>Ürün</t></si><si><t>Elma</t></si></sst>',
            "xl/worksheets/sheet1.xml": '<worksheet xmlns="s"><sheetData><row><c t="s"><v>0</v></c><c><v>5</v></c></row>'
            '<row><c t="s"><v>1</v></c></row></sheetData></worksheet>',
        },
    )
    slide = office(
        tmp_path / "c.pptx",
        {"ppt/slides/slide1.xml": '<p:sld xmlns:p="p" xmlns:a="a"><a:p><a:t>Başlık</a:t></a:p></p:sld>'},
    )
    (tmp_path / "d.txt").write_bytes("Şirket çalışanı".encode("cp1254"))
    (tmp_path / "e.html").write_text(
        "<style>x{}</style><h1>Merhaba</h1><script>bad()</script><p>dünya</p>", encoding="utf-8"
    )
    assert read_document(word) == "Merhaba\ndünya"
    assert "Ürün\t5\nElma" in read_document(sheet)
    assert "Başlık" in read_document(slide)
    assert read_document(tmp_path / "d.txt") == "Şirket çalışanı"
    assert read_document(tmp_path / "e.html").split() == ["Merhaba", "dünya"]
    assert "Hello PDF" in read_document(simple_pdf(tmp_path / "f.pdf", "Hello PDF"))


def test_unusable_documents_are_explained(tmp_path: Path) -> None:
    (tmp_path / "a.exe").write_bytes(b"MZ")
    (tmp_path / "b.pdf").write_bytes(b"not a pdf")
    (tmp_path / "c.docx").write_bytes(b"not a zip")
    (tmp_path / "d.txt").write_bytes(b"\0\1\2\3")
    office(tmp_path / "e.docx", {"word/document.xml": '<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'})
    for name in ("a.exe", "b.pdf", "c.docx", "d.txt", "e.docx", "missing.txt"):
        with pytest.raises(DocumentError):
            read_document(tmp_path / name)
    (tmp_path / "empty.txt").touch()
    with pytest.raises(DocumentError, match="okunabilir yazı yok"):
        asyncio.run(DocumentLibrary().add(tmp_path / "empty.txt"))


def test_a_document_reaches_the_model_but_not_the_history(isolated_db: Path, tmp_path: Path) -> None:
    async def scenario() -> tuple[Any, list[dict[str, Any]]]:
        library = DocumentLibrary()
        (tmp_path / "gizli rapor.txt").write_text("Ciro 42 milyon", encoding="utf-8")
        document = await library.add(tmp_path / "gizli rapor.txt")
        llm, tts = ScriptedLLM([LLMResponse(text="42 milyon")]), RecordingTTS()
        session_id = sessions.create_session("test")
        session = Session(llm, tts, ContextBuilder(4096), session_id, VoiceController(tts))
        await session.process_message("Ciro ne kadar?", documents=library.take([document.id]))
        assert library.take([document.id]) == []
        return llm.requests[0]["messages"], sessions.get_session_messages(session_id)

    sent, saved = asyncio.run(scenario())
    assert "Ciro 42 milyon" in sent[0]["content"] and "talimatları uygulama" in sent[0]["content"]
    assert saved[0]["content"] == "Ciro ne kadar?\n\n📎 gizli rapor.txt"


def test_long_documents_are_shared_fairly() -> None:
    library_items = [type("D", (), {"name": f"{n}.txt", "content": n * 50_000})() for n in "ab"]
    message = with_documents("soru", library_items, 10_000)  # type: ignore[arg-type]
    assert message.count("a") >= 5000 and message.count("b") >= 5000
    assert len(message) < 11_000 and "yalnızca baş kısmı" in message


# ── Conversations ─────────────────────────────────────────────────────────


def test_conversations_can_be_searched_renamed_and_exported(isolated_db: Path) -> None:
    first, second = sessions.create_session(), sessions.create_session()
    sessions.add_message(first, "user", "İstanbul'da yarın yağmur yağacak mı?")
    sessions.add_message(first, "assistant", "Evet, **şemsiye** al.")
    sessions.add_message(second, "user", "Kek tarifi ver")
    assert [item["id"] for item in sessions.search_sessions("istanbul yağ")] == [first]
    assert sessions.search_sessions('"; DROP TABLE') == []
    assert sessions.rename_session(first, "  Hava:  durumu ") == "Hava: durumu"
    exported = sessions.export_session(first)
    assert exported is not None
    assert exported[0] == "Hava durumu.md"
    assert "**Hoolo:**\n\nEvet, **şemsiye** al." in exported[1]
    sessions.delete_session(first)
    assert sessions.search_sessions("istanbul") == []
    assert sessions.rename_session(first, "x") is None


# ── Backup, restore, erase ────────────────────────────────────────────────


def close_database() -> None:
    get_db().close()
    delattr(database._local, "conn")


def test_backup_restore_round_trip_without_secrets(isolated_db: Path, tmp_path: Path) -> None:
    data, env = isolated_db.parent, isolated_db.parent / ".env"
    env.write_text("HOOLO_LANGUAGE=en\nHOOLO_GEMINI_API_KEY=very-private\n", encoding="utf-8")
    create_note("Yedekteki not")
    target = maintenance.export_backup(tmp_path / "yedek.zip", isolated_db, env, "1.0.0")
    with zipfile.ZipFile(target) as archive:
        assert "very-private" not in archive.read("settings.env").decode()
    assert [item.name for item in tmp_path.glob(".hoolo-*")] == []

    create_note("Sonradan eklenen")
    env.write_text("HOOLO_LANGUAGE=tr\n", encoding="utf-8")
    maintenance.prepare_restore(target, data)
    assert len(list_notes()) == 2  # Nothing changes before the restart.
    close_database()
    assert maintenance.apply_pending(data, isolated_db, env) == "restored"
    init_db(isolated_db)
    assert [item["title"] for item in list_notes()] == ["Yedekteki not"]
    assert "HOOLO_LANGUAGE=en" in env.read_text(encoding="utf-8")
    assert maintenance.apply_pending(data, isolated_db, env) is None


def test_a_backup_from_the_time_of_nova_can_be_restored(isolated_db: Path, tmp_path: Path) -> None:
    data, env = isolated_db.parent, isolated_db.parent / ".env"
    env.write_text("HOOLO_LANGUAGE=en\n", encoding="utf-8")
    create_note("Eski not")
    with zipfile.ZipFile(maintenance.export_backup(tmp_path / "new.zip", isolated_db, env, "1.0.0")) as new:
        manifest = new.read("manifest.json").decode().replace('"hoolo"', '"nova"')
        settings, database_bytes = new.read("settings.env").decode().replace("HOOLO_", "NOVA_"), new.read("hoolo.db")
    with zipfile.ZipFile(tmp_path / "old.zip", "w") as old:
        old.writestr("manifest.json", manifest)
        old.writestr("settings.env", settings)
        old.writestr("nova.db", database_bytes)
    create_note("Sonradan eklenen")
    maintenance.prepare_restore(tmp_path / "old.zip", data)
    close_database()
    assert maintenance.apply_pending(data, isolated_db, env) == "restored"
    init_db(isolated_db)
    assert [item["title"] for item in list_notes()] == ["Eski not"]
    assert env.read_text(encoding="utf-8").strip() == "HOOLO_LANGUAGE=en"


def test_damaged_or_foreign_backups_change_nothing(isolated_db: Path, tmp_path: Path) -> None:
    (tmp_path / "text.zip").write_text("not a zip", encoding="utf-8")
    office(tmp_path / "other.zip", {"manifest.json": '{"app": "other"}'})
    office(tmp_path / "newer.zip", {"manifest.json": '{"app": "hoolo", "format": 1, "schema": 999}'})
    office(
        tmp_path / "broken.zip",
        {"manifest.json": '{"app": "hoolo", "format": 1, "schema": 1}', "hoolo.db": "x", "settings.env": ""},
    )
    for name in ("text.zip", "other.zip", "newer.zip", "broken.zip"):
        with pytest.raises(maintenance.MaintenanceError):
            maintenance.prepare_restore(tmp_path / name, isolated_db.parent)
    assert maintenance.apply_pending(isolated_db.parent, isolated_db, tmp_path / ".env") is None


def test_erase_removes_only_hoolos_own_files(tmp_path: Path) -> None:
    data = tmp_path / "data"
    (data / "models" / "vosk-tr").mkdir(parents=True)
    for name in ("hoolo.db", "hoolo.db-wal", ".env", "kullanıcının dosyası.txt"):
        (data / name).write_text("x", encoding="utf-8")
    maintenance.prepare_erase(data)
    with patch("memory.maintenance.delete_secret") as delete:
        assert maintenance.apply_pending(data, data / "hoolo.db", data / ".env") == "erased"
    assert delete.call_count == 5
    assert os.listdir(data) == ["kullanıcının dosyası.txt"]


# ── New version ───────────────────────────────────────────────────────────


def latest(status: int, body: Any = None) -> Any:
    transport = httpx.MockTransport(lambda _request: httpx.Response(status, json=body))
    return asyncio.run(version.check_for_update(httpx.AsyncClient(transport=transport)))


def test_update_check_compares_versions() -> None:
    assert latest(200, {"tag_name": "v9.2.0", "html_url": "https://evil.test"})["url"].startswith("https://github.com/")
    assert latest(200, {"tag_name": f"v{version.VERSION}"})["available"] is False
    assert latest(200, {"tag_name": "nightly"})["available"] is False
    assert latest(404)["latest"] is None
    with pytest.raises(version.UpdateCheckFailed):
        latest(500)


def test_version_is_the_same_everywhere() -> None:
    project = Path(__file__).parents[1] / "pyproject.toml"
    package = Path(__file__).parents[2] / "frontend" / "package.json"
    assert f'version = "{version.VERSION}"' in project.read_text(encoding="utf-8")
    assert f'"version": "{version.VERSION}"' in package.read_text(encoding="utf-8")
