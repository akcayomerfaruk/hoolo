"""Writes the list of cities the user can choose from (frontend/src/features/places/cities.txt).

Source: https://download.geonames.org/export/dump/ (GeoNames, CC BY 4.0). Needed there:
cities5000.zip, admin1CodesASCII.txt and TR.zip, all in the folder given on the command line.

One block per country: ">TR", then "name <tab> region <tab> latitude <tab> longitude <tab> other names",
the biggest city first. Turkey has its 81 provinces and all their districts.
"""

from __future__ import annotations

import io
import re
import sys
import unicodedata
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[1] / "frontend" / "src" / "features" / "places" / "cities.txt"
MIN_PEOPLE = 15_000
FAMOUS_PEOPLE = 100_000
NAME, OTHER_NAMES, LATITUDE, LONGITUDE, KIND, COUNTRY, REGION, DISTRICT, PEOPLE = 1, 3, 4, 5, 7, 8, 10, 11, 14

# The city that gives its weather to a province with another name.
SEATS = {"Hatay": "Antakya", "Kocaeli": "İzmit", "Sakarya": "Adapazarı"}
SPELLING = {
    "Istanbul": "İstanbul", "Canakkale": "Çanakkale", "Hakkâri": "Hakkari", "Beypazari": "Beypazarı",
    "Muradiye / Berkri": "Muradiye",
}  # fmt: skip
# What Turkish speakers call them; the interface shows these names in Turkish and finds them in every language.
TURKISH = {
    "AE": "Abu Dhabi=Abu Dabi", "AF": "Kabul=Kabil", "AL": "Tirana=Tiran", "AM": "Yerevan=Erivan",
    "AT": "Vienna=Viyana", "AZ": "Baku=Bakü;Ganja=Gence;Naxçıvan=Nahçıvan", "BA": "Sarajevo=Saraybosna",
    "BE": "Brussels=Brüksel;Antwerp=Anvers", "BG": "Sofia=Sofya;Plovdiv=Filibe;Kardzhali=Kırcaali",
    "CH": "Zürich=Zürih;Geneva=Cenevre", "CN": "Beijing=Pekin;Shanghai=Şanghay",
    "CU": "Havana=Havana", "CY": "Nicosia=Lefkoşa;Kyrenia=Girne;Famagusta=Gazimağusa;Larnaca=Larnaka;Paphos=Baf",
    "CZ": "Prague=Prag", "DE": "Munich=Münih", "DK": "Copenhagen=Kopenhag", "DZ": "Algiers=Cezayir",
    "EG": "Cairo=Kahire;Alexandria=İskenderiye", "ES": "Barcelona=Barselona;Sevilla=Sevilla",
    "FR": "Marseille=Marsilya;Strasbourg=Strazburg", "GB": "London=Londra;Edinburgh=Edinburg",
    "GE": "Tbilisi=Tiflis;Batumi=Batum", "GR": "Athens=Atina;Thessaloníki=Selanik;"
    "Komotiní=Gümülcine;Xánthi=İskeçe;Alexandroupoli=Dedeağaç", "HU": "Budapest=Budapeşte",
    "IL": "Jerusalem=Kudüs;Haifa=Hayfa", "IN": "New Delhi=Yeni Delhi;Mumbai=Mumbai;Kolkata=Kalküta",
    "IQ": "Baghdad=Bağdat;Mosul=Musul;Kirkuk=Kerkük;Erbil=Erbil;Basrah=Basra",
    "IR": "Tehran=Tahran;Tabriz=Tebriz;Isfahan=İsfahan;Mashhad=Meşhed;Shiraz=Şiraz",
    "IT": "Rome=Roma;Milan=Milano;Venice=Venedik;Florence=Floransa;Naples=Napoli;Turin=Torino;Genoa=Cenova",
    "JO": "Amman=Amman", "KR": "Seoul=Seul", "KZ": "Almaty=Almatı", "LB": "Beirut=Beyrut;Tripoli=Trablusşam",
    "LU": "Luxembourg=Lüksemburg", "LY": "Tripoli=Trablus;Benghazi=Bingazi", "MD": "Chisinau=Kişinev",
    "MK": "Skopje=Üsküp;Bitola=Manastır", "MX": "Mexico City=Meksiko", "PL": "Warsaw=Varşova",
    "PT": "Lisbon=Lizbon", "RO": "Bucharest=Bükreş;Constanţa=Köstence",
    "RS": "Belgrade=Belgrad;Niš=Niş", "RU": "Moscow=Moskova", "SA": "Makkah=Mekke;Madinah=Medine;Riyadh=Riyad;Jeddah=Cidde",
    "SG": "Singapore=Singapur", "SY": "Damascus=Şam;Aleppo=Halep;Latakia=Lazkiye;Homs=Humus;Ar Raqqah=Rakka;Idlib=İdlib",
    "TM": "Ashgabat=Aşkabat", "UA": "Odesa=Odessa;Kyiv=Kiev", "UZ": "Tashkent=Taşkent;Samarkand=Semerkant;Bukhara=Buhara",
    "XK": "Pristina=Priştine;Prizren=Prizren",
}  # fmt: skip


def plain(name: str) -> str:
    """As in frontend/src/core/fold.ts."""
    lowered = name.replace("İ", "i").replace("I", "i").lower().replace("ı", "i")
    return "".join(mark for mark in unicodedata.normalize("NFKD", lowered) if not unicodedata.combining(mark))


def rows(archive: Path, name: str) -> Iterator[list[str]]:
    with zipfile.ZipFile(archive) as packed, io.TextIOWrapper(packed.open(name), encoding="utf-8") as lines:
        for line in lines:
            yield line.rstrip("\n").split("\t")


def region_name(name: str) -> str:
    name = name.removesuffix(" Province").strip()
    return SPELLING.get(name, name)


def other_names(row: list[str]) -> list[str]:
    """How the people there and their neighbours write it: München for Munich."""
    if int(row[PEOPLE]) < FAMOUS_PEOPLE:
        return []
    found, known = [], [plain(row[NAME])]
    for name in row[OTHER_NAMES].split(","):
        simple = plain(name)
        is_name = 4 <= len(name) <= 24 and name[0].isupper() and not name.isupper() and re.fullmatch(r"[a-zßæøđłœ' -]+", simple)
        if is_name and not any(simple.startswith(other) or other.startswith(simple) for other in known):
            found.append(name)
            known.append(simple)
    return found


def line(name: str, region: str, row: list[str], names: str = "") -> str:
    shown = "" if plain(region) == plain(name) else region
    return f"{name}\t{shown}\t{float(row[LATITUDE]):.2f}\t{float(row[LONGITUDE]):.2f}\t{names}".rstrip("\t")


def turkey(source: Path, regions: dict[str, str]) -> list[str]:
    places: dict[tuple[str, ...], list[str]] = {}
    districts = []
    for row in rows(source / "TR.zip", "TR.txt"):
        if row[KIND] == "ADM2":
            districts.append(row)
        elif row[KIND].startswith("PPL"):
            # Villages share their names with districts elsewhere in the province, so the district counts too.
            for key in ((row[REGION], plain(row[NAME])), (row[REGION], row[DISTRICT], plain(row[NAME]))):
                if key not in places or int(row[PEOPLE]) > int(places[key][PEOPLE]):
                    places[key] = row
    provinces = []
    for code, name in regions.items():
        if code.startswith("TR."):
            seat = places[code[3:], plain(SEATS.get(name, name))]
            provinces.append((int(seat[PEOPLE]), name, seat))
    lines = [line(name, "", seat) for _, name, seat in sorted(provinces, key=lambda item: -item[0])]
    smaller = []
    for row in districts:
        name = SPELLING.get(row[NAME], row[NAME]).removesuffix(" İlçesi")
        province = regions[f"TR.{row[REGION]}"]
        if plain(name) not in (plain(province), "merkez"):
            # The town itself; the middle of a district can be a mountain.
            smaller.append((name, province, places.get((row[REGION], row[DISTRICT], plain(name)), row)))
    smaller.sort(key=lambda item: (plain(item[0]), plain(item[1])))
    return lines + [line(*item) for item in smaller]


def main(source: Path) -> None:
    regions = {}
    for entry in (source / "admin1CodesASCII.txt").read_text(encoding="utf-8").splitlines():
        code, name, *_ = entry.split("\t")
        regions[code] = region_name(name)
    countries: dict[str, list[list[str]]] = defaultdict(list)
    for row in rows(source / "cities5000.zip", "cities5000.txt"):
        # PPLX is a part of a city; it has the same weather.
        if row[KIND] != "PPLX" and row[COUNTRY] != "TR":
            countries[row[COUNTRY]].append(row)
    blocks = {"TR": turkey(source, regions)}
    for country, cities in countries.items():
        cities.sort(key=lambda row: -int(row[PEOPLE]))
        turkish = dict(pair.split("=") for pair in TURKISH.get(country, "").split(";") if pair)
        lines, seen = [], set()
        for position, row in enumerate(cities):
            region = regions.get(f"{country}.{row[REGION]}", "")
            key = (plain(row[NAME]), region)
            is_kept = int(row[PEOPLE]) >= MIN_PEOPLE or row[KIND] in ("PPLC", "PPLA") or position < 10
            if is_kept and key not in seen:
                seen.add(key)
                # The Turkish name comes first, marked, because the interface shows it.
                names = [f"={turkish.pop(row[NAME])}"] if row[NAME] in turkish else []
                lines.append(line(row[NAME], region, row, ",".join(names + other_names(row))))
        if turkish:
            print(f"{country}: not found {', '.join(turkish)}")
        blocks[country] = lines
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join("\n".join([f">{country}", *blocks[country]]) for country in sorted(blocks)) + "\n"
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(blocks)} countries, {sum(map(len, blocks.values()))} cities, {len(text.encode()) / 1e6:.2f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
