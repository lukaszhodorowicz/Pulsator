"""Wybór języka panelu (pl albo en): PULSATOR_LANG, język zapisany w katalogu danych, system."""

import locale
import os
import platform
from collections.abc import Callable, Mapping
from pathlib import Path

JEZYKI = ("pl", "en")
DOMYSLNY = "en"
ZMIENNA = "PULSATOR_LANG"
PLIK = "jezyk"
ZMIENNE_SYSTEMU = ("LC_ALL", "LC_MESSAGES", "LANG")

# Ostatnio odczytany plik języka: (ścieżka, znacznik zmiany, język); bez czytania pliku co napis.
_odczyt: tuple[Path, int, str | None] | None = None


class BladJezyka(ValueError):
    """Język spoza listy JEZYKI."""


def rozpoznaj(tekst: str | None) -> str | None:
    """»pl«, »pl_PL.UTF-8«, »Polish_Poland« → pl; »en…« → en; reszta (także pusty) → None."""
    t = (tekst or "").strip().casefold()
    if t.startswith(("pl", "polish")):
        return "pl"
    if t.startswith(("en", "english")):
        return "en"
    return None


def katalog_danych() -> Path:
    """Katalog danych Pulsatora, ten sam co katalog bazy (XDG_DATA_HOME, APPDATA, ~/.local)."""
    from pulsator.baza import domyslna_sciezka

    return domyslna_sciezka().parent


def sciezka_jezyka(katalog: Path | None = None) -> Path:
    return (katalog if katalog is not None else katalog_danych()) / PLIK


def zapisany_jezyk(katalog: Path | None = None) -> str | None:
    """Język zapisany przez `pulsator zainstaluj` albo przełącznik w panelu; brak pliku → None."""
    global _odczyt
    plik = sciezka_jezyka(katalog)
    try:
        znacznik = plik.stat().st_mtime_ns
    except OSError:
        return None
    if _odczyt is not None and _odczyt[0] == plik and _odczyt[1] == znacznik:
        return _odczyt[2]
    try:
        jezyk = rozpoznaj(plik.read_text(encoding="utf-8"))
    except OSError:
        return None
    _odczyt = (plik, znacznik, jezyk)
    return jezyk


def zapisz_jezyk(jezyk: str, katalog: Path | None = None) -> Path:
    """Zapisuje język w katalogu danych; panel i usługa biorą go od następnego napisu."""
    global _odczyt
    if jezyk not in JEZYKI:
        raise BladJezyka(jezyk)
    plik = sciezka_jezyka(katalog)
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_text(jezyk + "\n", encoding="utf-8")
    _odczyt = None
    return plik


def jezyk_systemu(
    srodowisko: Mapping[str, str] | None = None,
    system: str | None = None,
    jezyk_locale: Callable[[], str | None] | None = None,
) -> str:
    """Pierwsza niepusta z LC_ALL, LC_MESSAGES, LANG (na Windowsie bez nich: locale); inaczej en."""
    env = os.environ if srodowisko is None else srodowisko
    for nazwa in ZMIENNE_SYSTEMU:
        if env.get(nazwa):
            return "pl" if rozpoznaj(env[nazwa]) == "pl" else DOMYSLNY
    if (system or platform.system()) == "Windows":
        odczyt = jezyk_locale or (lambda: locale.getlocale()[0])
        return "pl" if rozpoznaj(odczyt()) == "pl" else DOMYSLNY
    return DOMYSLNY


def biezacy_jezyk(srodowisko: Mapping[str, str] | None = None, katalog: Path | None = None) -> str:
    """Język w kolejności: PULSATOR_LANG, język zapisany w katalogu danych, język systemu, en."""
    env = os.environ if srodowisko is None else srodowisko
    return rozpoznaj(env.get(ZMIENNA)) or zapisany_jezyk(katalog) or jezyk_systemu(env)


def jezyk_instalacji(podany: str | None, katalog: Path) -> str:
    """`pulsator zainstaluj`: podany język zapisuje; bez niego pierwsza instalacja zapisuje
    język systemu, a powtórna zostawia zapisany."""
    if podany:
        zapisz_jezyk(podany, katalog)
        return podany
    zapisany = zapisany_jezyk(katalog)
    if zapisany:
        return zapisany
    systemowy = jezyk_systemu()
    zapisz_jezyk(systemowy, katalog)
    return systemowy
