"""Writes the licences of everything Hoolo ships into build/THIRD_PARTY_LICENSES.txt."""

from __future__ import annotations

import json
import re
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "frontend" / "node_modules"
TARGET = ROOT / "build" / "THIRD_PARTY_LICENSES.txt"
SHIPPED_EXTRAS = ("spotify", "google")
LICENCE_FILE = re.compile(r"(licen[cs]e|copying|notice)", re.IGNORECASE)


def python_packages() -> dict[str, metadata.Distribution]:
    """Hoolo's requirements and theirs, as installed in this environment."""
    found: dict[str, metadata.Distribution] = {}
    pending = [("hoolo", SHIPPED_EXTRAS)]
    while pending:
        name, extras = pending.pop()
        try:
            distribution = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        for line in distribution.requires or []:
            requirement = Requirement(line)
            wanted = requirement.marker is None or any(
                requirement.marker.evaluate({"extra": extra}) for extra in ("", *extras)
            )
            key = re.sub(r"[-_.]+", "-", requirement.name).lower()
            if wanted and key not in found:
                try:
                    found[key] = metadata.distribution(key)
                except metadata.PackageNotFoundError:
                    continue
                pending.append((key, tuple(requirement.extras)))
    return found


def python_entry(distribution: metadata.Distribution) -> tuple[str, str, str]:
    details = distribution.metadata
    classifiers = [
        value.rsplit("::", 1)[-1].strip() for value in details.get_all("Classifier", []) if value.startswith("License")
    ]
    licence = (
        details.get("License-Expression") or ", ".join(classifiers) or (details.get("License") or "").split("\n")[0]
    )
    texts = [
        Path(str(distribution.locate_file(file))).read_text(encoding="utf-8", errors="replace")
        for file in distribution.files or []
        if ".dist-info" in str(file)
        and LICENCE_FILE.search(file.name)
        and Path(str(distribution.locate_file(file))).is_file()
    ]
    return f"{details['Name']} {distribution.version}", licence, "\n\n".join(texts)


def node_packages() -> list[tuple[str, str, str]]:
    entries, seen = [], set()
    pending = list(json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["dependencies"])
    while pending:
        name = pending.pop()
        folder = MODULES / name
        if name in seen or not (folder / "package.json").is_file():
            continue
        seen.add(name)
        details = json.loads((folder / "package.json").read_text(encoding="utf-8"))
        pending += details.get("dependencies", {})
        texts = [
            file.read_text(encoding="utf-8", errors="replace")
            for file in sorted(folder.iterdir())
            if file.is_file() and LICENCE_FILE.search(file.name)
        ]
        entries.append((f"{name} {details['version']}", str(details.get("license", "")), "\n\n".join(texts)))
    return entries


def main() -> None:
    entries = [python_entry(item) for item in python_packages().values()] + node_packages()
    entries.sort(key=lambda entry: entry[0].lower())
    unknown = [name for name, licence, text in entries if not licence and not text]
    line = "=" * 78
    parts = [
        "Hoolo includes the following open source software.",
        "The licences of Electron and Chromium are in LICENSE.electron.txt and LICENSES.chromium.html.",
        "The list of cities comes from GeoNames (https://www.geonames.org), licence CC BY 4.0.",
        "Python is distributed under the PSF licence: https://docs.python.org/3/license.html",
        *(
            f"{line}\n{name}\nLicence: {licence or 'see below'}\n{line}\n\n{text.strip()}"
            for name, licence, text in entries
        ),
    ]
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"{len(entries)} packages -> {TARGET}")  # noqa: T201 - a command line tool
    if unknown:
        raise SystemExit(f"No licence found for: {', '.join(unknown)}")


if __name__ == "__main__":
    main()
