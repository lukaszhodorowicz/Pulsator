"""Odczyt plików plist z LaunchAgents i parsowanie wydruku polecenia launchctl print."""

import plistlib
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pulsator.zrodla.launchd_harmonogram import KalendarzLaunchd

WZOR_LICZBY = re.compile(r"^(-?\d+)\b")


@dataclass(frozen=True)
class WpisLaunchd:
    etykieta: str
    sciezka: Path
    polecenie: str
    kalendarz: KalendarzLaunchd | None
    interwal: int | None
    ciagly: bool
    przy_logowaniu: bool
    wstrzymany: bool


@dataclass(frozen=True)
class OdczytLaunchctl:
    zaladowany: bool
    stan: str | None = None
    pid: int | None = None
    ostatni_kod: int | None = None
    uruchomienia: int | None = None
    sygnal: str | None = None


def _parsuj_int(wartosc: str) -> int | None:
    dopasowanie = WZOR_LICZBY.match(wartosc.strip())
    return int(dopasowanie.group(1)) if dopasowanie else None


def parsuj_wydruk_launchctl(wyjscie: str) -> OdczytLaunchctl:
    """Parsuje pola state, pid, runs, last exit code i sygnał z `launchctl print`."""
    stan: str | None = None
    pid: int | None = None
    ostatni_kod: int | None = None
    uruchomienia: int | None = None
    sygnal: str | None = None
    glebokosc = 0
    ma_blok = False

    for surowa in wyjscie.splitlines():
        linia = surowa.strip()
        if not linia:
            continue
        if linia == "}":
            glebokosc = max(0, glebokosc - 1)
            continue
        if linia.endswith("{"):
            if glebokosc == 0:
                ma_blok = True
            glebokosc += 1
            continue
        poziom_glowny = (glebokosc == 1) if ma_blok else (glebokosc == 0)
        if not poziom_glowny or "=" not in linia:
            continue
        klucz, wartosc = (czesc.strip() for czesc in linia.split("=", 1))
        klucz_m = klucz.lower()
        if klucz_m == "state":
            stan = wartosc.lower() or None
        elif klucz_m == "pid":
            liczba = _parsuj_int(wartosc)
            pid = liczba if liczba is not None and liczba > 0 else None
        elif klucz_m == "runs":
            liczba = _parsuj_int(wartosc)
            uruchomienia = liczba if liczba is not None and liczba >= 0 else None
        elif klucz_m == "last exit code":
            ostatni_kod = None if "(never exited)" in wartosc.lower() else _parsuj_int(wartosc)
        elif klucz_m == "last terminating signal":
            if wartosc and wartosc.lower() not in {"(none)", "none"}:
                sygnal = wartosc

    return OdczytLaunchctl(
        zaladowany=True,
        stan=stan,
        pid=pid,
        ostatni_kod=ostatni_kod,
        uruchomienia=uruchomienia,
        sygnal=sygnal,
    )


def _polecenie_z_plist(dane: dict[str, Any]) -> str:
    program = dane.get("Program")
    program_tekst = program if isinstance(program, str) and program else None
    argumenty_surowe = dane.get("ProgramArguments")
    argumenty = [str(a) for a in argumenty_surowe] if isinstance(argumenty_surowe, list) else []
    if program_tekst and argumenty:
        if argumenty[0] == program_tekst:
            czesci = argumenty
        elif argumenty[0] == Path(program_tekst).name:
            czesci = [program_tekst, *argumenty[1:]]
        else:
            czesci = [program_tekst, *argumenty]
    elif argumenty:
        czesci = argumenty
    elif program_tekst:
        czesci = [program_tekst]
    else:
        czesci = []
    return shlex.join(czesci) if czesci else ""


def _czy_ciagly(dane: dict[str, Any]) -> bool:
    utrzymuj = dane.get("KeepAlive")
    if isinstance(utrzymuj, bool):
        return utrzymuj
    if isinstance(utrzymuj, dict):
        return bool(utrzymuj)
    return False


def wczytaj_plik_plist(sciezka: Path) -> WpisLaunchd | None:
    """Wczytuje plik plist LaunchAgenta; zwraca None dla plików uszkodzonych albo bez Label."""
    try:
        with sciezka.open("rb") as plik:
            dane = plistlib.load(plik)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    if not isinstance(dane, dict):
        return None
    etykieta = dane.get("Label")
    if not isinstance(etykieta, str) or not etykieta.strip():
        return None
    kalendarz_surowy = dane.get("StartCalendarInterval")
    kalendarz: KalendarzLaunchd | None = (
        kalendarz_surowy if isinstance(kalendarz_surowy, (dict, list)) else None
    )
    interwal_surowy = dane.get("StartInterval")
    interwal = (
        interwal_surowy
        if isinstance(interwal_surowy, int) and not isinstance(interwal_surowy, bool)
        else None
    )
    return WpisLaunchd(
        etykieta=etykieta.strip(),
        sciezka=sciezka,
        polecenie=_polecenie_z_plist(dane),
        kalendarz=kalendarz,
        interwal=interwal,
        ciagly=_czy_ciagly(dane),
        przy_logowaniu=bool(dane.get("RunAtLoad", False)),
        wstrzymany=bool(dane.get("Disabled", False)),
    )
