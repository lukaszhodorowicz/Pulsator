"""Wykrywanie skilli Claude Code z ~/.claude/skills oraz z zainstalowanych wtyczek (S24)."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

KLUCZ_YAML = re.compile(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$")
ZNACZNIKI_BLOKU = {"|", "|-", "|+", ">", ">-", ">+"}


@dataclass(frozen=True)
class Skill:
    nazwa: str
    opis: str

    def do_slownika(self) -> dict[str, str]:
        return {"nazwa": self.nazwa, "opis": self.opis}


def _odcudzyslow(tekst: str) -> str:
    tekst = tekst.strip()
    if len(tekst) >= 2 and tekst[0] == tekst[-1] == '"':
        return tekst[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if len(tekst) >= 2 and tekst[0] == tekst[-1] == "'":
        return tekst[1:-1].replace("''", "'")
    return tekst


def _rozbierz_naglowek(tresc: str) -> dict[str, str]:
    """Czyta proste pola (name, description) z nagłówka YAML (--- ... ---) pliku SKILL.md."""
    linie = tresc.lstrip("\ufeff").splitlines()
    if not linie or linie[0].strip() != "---":
        return {}
    koniec = next((i for i in range(1, len(linie)) if linie[i].strip() in ("---", "...")), None)
    if koniec is None:
        return {}
    naglowek = linie[1:koniec]
    pola: dict[str, str] = {}
    i = 0
    while i < len(naglowek):
        linia = naglowek[i]
        dopasowanie = KLUCZ_YAML.match(linia)
        if not dopasowanie:
            i += 1
            continue
        klucz, surowa = dopasowanie.group(1), dopasowanie.group(2).strip()
        if surowa in ZNACZNIKI_BLOKU or surowa == "":
            wiersze: list[str] = []
            i += 1
            while i < len(naglowek):
                nastepna = naglowek[i]
                if nastepna.strip() == "":
                    i += 1
                    continue
                if not nastepna.startswith((" ", "\t")):
                    break
                wiersze.append(nastepna.strip())
                i += 1
            pola[klucz] = " ".join(wiersze).strip()
            continue
        wiersze = [_odcudzyslow(surowa)]
        i += 1
        while i < len(naglowek) and naglowek[i].startswith((" ", "\t")):
            fragment = naglowek[i].strip()
            if fragment:
                wiersze.append(fragment)
            i += 1
        pola[klucz] = " ".join(wiersze).strip()
    return pola


def _czytaj_plik_skilla(plik: Path) -> Skill | None:
    try:
        tresc = plik.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    pola = _rozbierz_naglowek(tresc)
    nazwa = pola.get("name", "").strip() or plik.parent.name
    opis = pola.get("description", "").strip()
    return Skill(nazwa=nazwa, opis=opis)


def _bezpieczne_podkatalogi(katalog: Path) -> list[Path]:
    if not katalog.is_dir():
        return []
    try:
        wpisy = sorted(katalog.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    return [w for w in wpisy if not w.name.startswith(".") and w.is_dir()]


def _skille_z_katalogu(katalog_skilli: Path) -> list[Skill]:
    wynik: list[Skill] = []
    for podkatalog in _bezpieczne_podkatalogi(katalog_skilli):
        plik = podkatalog / "SKILL.md"
        if plik.is_file():
            skill = _czytaj_plik_skilla(plik)
            if skill is not None:
                wynik.append(skill)
    return wynik


def _czytaj_json(sciezka: Path) -> dict[str, Any]:
    if not sciezka.is_file():
        return {}
    try:
        dane = json.loads(sciezka.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dane if isinstance(dane, dict) else {}


def _wylaczone_wtyczki(katalog_claude: Path) -> set[str]:
    ustawienia = _czytaj_json(katalog_claude / "settings.json")
    wlaczone = ustawienia.get("enabledPlugins")
    if not isinstance(wlaczone, dict):
        return set()
    return {str(k) for k, v in wlaczone.items() if v is False}


def _katalogi_zainstalowanych_wtyczek(katalog_claude: Path) -> list[Path]:
    katalog_wtyczek = katalog_claude / "plugins"
    wylaczone = _wylaczone_wtyczki(katalog_claude)
    zainstalowane = katalog_wtyczek / "installed_plugins.json"
    wynik: list[Path] = []
    if zainstalowane.is_file():
        dane = _czytaj_json(zainstalowane)
        wtyczki = dane.get("plugins")
        if isinstance(wtyczki, dict):
            for klucz, wpisy in wtyczki.items():
                if str(klucz) in wylaczone or not isinstance(wpisy, list):
                    continue
                for wpis in wpisy:
                    sciezka = wpis.get("installPath") if isinstance(wpis, dict) else None
                    if isinstance(sciezka, str) and sciezka:
                        wynik.append(Path(sciezka))
    else:
        for rynek in _bezpieczne_podkatalogi(katalog_wtyczek / "cache"):
            for wtyczka in _bezpieczne_podkatalogi(rynek):
                wynik.extend(_bezpieczne_podkatalogi(wtyczka))
    for koszyk in _bezpieczne_podkatalogi(katalog_wtyczek / "synced"):
        wynik.extend(_bezpieczne_podkatalogi(koszyk))
    return wynik


def wykryj_skille(katalog_claude: Path | None = None) -> list[Skill]:
    """Zwraca listę skilli z ~/.claude/skills/*/SKILL.md i zainstalowanych wtyczek Claude Code."""
    katalog = katalog_claude if katalog_claude is not None else Path.home() / ".claude"
    znalezione: dict[str, Skill] = {}
    katalogi_skilli = [katalog / "skills"] + [
        w / "skills" for w in _katalogi_zainstalowanych_wtyczek(katalog)
    ]
    for zrodlo in katalogi_skilli:
        for skill in _skille_z_katalogu(zrodlo):
            znalezione.setdefault(skill.nazwa, skill)
    return sorted(znalezione.values(), key=lambda s: s.nazwa.casefold())
