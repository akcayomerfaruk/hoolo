from __future__ import annotations

import datetime as dt
import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from actions.files import _summary
from desktop import DesktopError, changes, files
from desktop.apps import AppCatalog, InstalledApp
from desktop.clipboard import ClipboardHistory
from desktop.windows import Box, Window, find_window, grid_boxes, target_box
from memory.desktop_state import list_file_operations


@pytest.fixture
def home(tmp_path: Path, isolated_db: Path) -> Iterator[Path]:
    """A pretend user profile, so no real personal file is ever touched."""
    root = tmp_path / "profile"
    for name, _identifier in files.KNOWN_FOLDERS.values():
        (root / name).mkdir(parents=True)
    with (
        patch("desktop.files.profile_folder", return_value=root),
        patch("desktop.files.known_folder", side_effect=lambda name: root / files.KNOWN_FOLDERS[name][0]),
    ):
        yield root


def write(path: Path, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def names(folder: Path) -> set[str]:
    return {str(item.relative_to(folder)).replace(os.sep, "/") for item in folder.rglob("*") if item.is_file()}


def test_tidy_sorts_files_and_undo_restores_everything(home: Path) -> None:
    downloads = home / "Downloads"
    for name in ("rapor.pdf", "foto.JPG", "kurulum.exe", "bilinmeyen.xyz", "yarim.crdownload", "kısayol.lnk"):
        write(downloads / name)
    write(downloads / "klasör" / "iç.pdf")
    before = names(downloads)
    assert "4 dosya düzenlendi" in changes.tidy("İndirilenler")
    assert names(downloads) == {
        "Belgeler/rapor.pdf",
        "Resimler/foto.JPG",
        "Kurulumlar/kurulum.exe",
        "Diğer/bilinmeyen.xyz",
        "yarim.crdownload",
        "kısayol.lnk",
        "klasör/iç.pdf",
    }
    assert "4 dosya eski yerine döndü" in changes.undo()
    assert names(downloads) == before
    assert not (downloads / "Belgeler").exists()
    assert list_file_operations()[0]["undone_at"]
    with pytest.raises(DesktopError):
        changes.undo()


def test_moving_never_overwrites(home: Path) -> None:
    source = write(home / "Desktop" / "not.txt", "yeni")
    existing = write(home / "Documents" / "not.txt", "eski")
    changes.move([str(source)], "Belgeler")
    assert existing.read_text(encoding="utf-8") == "eski"
    assert (home / "Documents" / "not (2).txt").read_text(encoding="utf-8") == "yeni"


def test_undo_does_not_replace_a_file_that_appeared_meanwhile(home: Path) -> None:
    source = write(home / "Desktop" / "a.txt", "ilk")
    changes.move([str(source)], "Belgeler")
    write(source, "sonradan")
    assert "geri alınamadı" in changes.undo()
    assert source.read_text(encoding="utf-8") == "sonradan"
    assert (home / "Documents" / "a.txt").read_text(encoding="utf-8") == "ilk"


def test_rename_patterns(home: Path) -> None:
    folder = home / "Pictures"
    for name in ("b.png", "a.png", "c.txt"):
        write(folder / name)
    changes.rename("Resimler", "tatil {no}", extensions=["png"])
    assert names(folder) == {"tatil 01.png", "tatil 02.png", "c.txt"}
    changes.rename("Resimler", "deniz", find="TATIL")
    assert names(folder) == {"deniz 01.png", "deniz 02.png", "c.txt"}
    for bad in ("sabit", 'a/b:*?"', "con"):
        with pytest.raises(DesktopError):
            changes.rename("Resimler", bad if bad != 'a/b:*?"' else '/:*?"')


@pytest.mark.parametrize("path", ["C:/Windows/System32", "relative.txt", "..\\..\\Windows"])
def test_other_places_are_refused(home: Path, path: str) -> None:
    with pytest.raises(DesktopError):
        files.check_personal(Path(path))


def test_hidden_and_application_data_are_refused(home: Path) -> None:
    for path in (home / "AppData" / "x.txt", home / ".ssh" / "id", home / "Documents" / ".." / "AppData" / "y"):
        with pytest.raises(DesktopError):
            files.check_personal(path)
    with pytest.raises(DesktopError):
        files.recycle([str(home / "Documents")])


def test_search_matches_all_words_and_skips_private_places(home: Path) -> None:
    write(home / "Documents" / "Fatura Ocak.pdf")
    write(home / "Documents" / "Fatura Şubat.docx")
    write(home / "AppData" / "fatura gizli.pdf")
    old = write(home / "Desktop" / "fatura eski.pdf")
    long_ago = (dt.datetime.now() - dt.timedelta(days=400)).timestamp()
    os.utime(old, (long_ago, long_ago))
    assert [item["name"] for item in files.search("fatura", extensions=["pdf"])] == [
        "Fatura Ocak.pdf",
        "fatura eski.pdf",
    ]
    recent = files.search("", extensions=[".pdf"], modified_within_days=30)
    assert [item["name"] for item in recent] == ["Fatura Ocak.pdf"]
    with pytest.raises(DesktopError):
        files.search("")


def test_approval_shows_what_would_happen(home: Path) -> None:
    write(home / "Downloads" / "a.pdf")
    assert "1 dosya" in _summary({"action": "tidy", "folder": "İndirilenler"})
    assert "a.pdf → b.pdf" in _summary({"action": "rename", "folder": "İndirilenler", "pattern": "b"})
    assert (home / "Downloads" / "a.pdf").exists()


def window(process: str, title: str, handle: int = 1) -> Window:
    return Window(handle, title, process, Box(0, 0, 10, 10), minimized=False, maximized=False)


def test_window_search_prefers_the_program_over_a_title() -> None:
    windows = [window("chrome", "Spotify indir - Google Chrome", 1), window("Spotify", "Şarkı", 2)]
    assert find_window("spotify", windows).handle == 2
    assert find_window("", windows).handle == 1
    with pytest.raises(DesktopError):
        find_window("excel", windows)


@pytest.mark.parametrize("count", [1, 2, 3, 4, 5, 6])
def test_tiled_windows_fit_the_screen_without_overlap(count: int) -> None:
    area = Box(0, 0, 1920, 1040)
    boxes = grid_boxes(area, count)
    assert len(boxes) == count
    covered = sum(box.width * box.height for box in boxes)
    assert covered == pytest.approx(area.width * area.height, rel=0.01)
    assert all(box.x + box.width <= 1920 and box.y + box.height <= 1040 for box in boxes)
    assert target_box(area, "right") == Box(960, 0, 960, 1040)


def test_apps_are_found_by_everyday_names() -> None:
    catalog = AppCatalog()
    found = [InstalledApp(name, name) for name in ("Google Chrome", "Hesap Makinesi", "Word", "WordPad", "Notepad++")]
    with patch.object(catalog, "_load", return_value=found):
        assert catalog.find("chrome").name == "Google Chrome"
        assert catalog.find("calculator").name == "Hesap Makinesi"
        assert catalog.find("word").name == "Word"
        assert catalog.find("HESAP MAKİNESİ").name == "Hesap Makinesi"
        with pytest.raises(DesktopError):
            catalog.find("photoshop")


def test_clipboard_history_is_short_and_without_repeats() -> None:
    history = ClipboardHistory(capacity=3)
    for words in ("bir", "iki", "bir", "  ", "üç", "dört"):
        history.add(words)
    assert [item["text"] for item in history.entries()] == ["dört", "üç", "bir"]
    assert [item["text"] for item in history.entries("ÜÇ")] == ["üç"]
    history.clear()
    assert history.entries() == []
