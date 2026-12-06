"""Źródło automatów launchd dla macOS: pliki plist z ~/Library/LaunchAgents i launchctl print."""

import os
import platform
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pulsator.model import Automat, Przebieg, Rodzaj, StanUslugi, Wynik
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.zegar import SystemowyZegar, Zegar
from pulsator.zrodla.launchd_harmonogram import (
    nastepny_termin_interwalu,
    nastepny_termin_kalendarza,
    opis_harmonogramu,
)
from pulsator.zrodla.launchd_odczyt import (
    OdczytLaunchctl,
    WpisLaunchd,
    parsuj_wydruk_launchctl,
    wczytaj_plik_plist,
)

__all__ = [
    "OdczytLaunchctl",
    "StanUslugiLaunchd",
    "WpisLaunchd",
    "ZrodloLaunchd",
    "parsuj_wydruk_launchctl",
]

PREFIKS_ID = "launchd:"
STANY_STOJACE = {"not running", "waiting", "spawn scheduled"}


@dataclass(frozen=True)
class StanUslugiLaunchd(StanUslugi):
    """StanUslugi z polami launchctl; zbieracz zapisuje go do bazy jak każdy stan usługi."""

    pid: int | None = None
    ostatni_kod: int | None = None
    stan_launchd: str | None = None
    uruchomienia: int | None = None

    @property
    def od_kiedy(self) -> datetime | None:
        return self.od


@dataclass(frozen=True)
class _ZapamietanyOdczyt:
    ostatni_kod: int | None
    czas: datetime
    uruchomienia: int | None
    sygnal: str | None
    pid: int | None


def _powod_postoju(odczyt: OdczytLaunchctl) -> str:
    if not odczyt.zaladowany:
        return "usługa niezaładowana"
    if odczyt.sygnal:
        return f"usługa stoi ({odczyt.sygnal})"
    if odczyt.ostatni_kod is not None:
        return f"usługa stoi (kod wyjścia {odczyt.ostatni_kod})"
    return "usługa stoi"


def _domyslny_uid() -> int | None:
    pobierz = getattr(os, "getuid", None)
    wynik = pobierz() if callable(pobierz) else None
    return wynik if isinstance(wynik, int) else None


def _powod_bledu(odczyt: OdczytLaunchctl) -> str:
    return f"sygnał {odczyt.sygnal}" if odczyt.sygnal else f"kod wyjścia {odczyt.ostatni_kod}"


class ZrodloLaunchd:
    """Źródło automatów użytkownika macOS oparte o ~/Library/LaunchAgents i launchctl print."""

    def __init__(
        self,
        katalog: Path | None = None,
        polecenia: Polecenia | None = None,
        zegar: Zegar | None = None,
        uid: int | None = None,
        maszyna: str | None = None,
        system: str | None = None,
    ) -> None:
        self._katalog = katalog or (Path.home() / "Library" / "LaunchAgents")
        self._polecenia: Polecenia = polecenia or SystemowePolecenia()
        self._zegar: Zegar = zegar or SystemowyZegar()
        self._uid: int | None = uid
        self._maszyna = maszyna if maszyna is not None else platform.node()
        self._system = system if system is not None else platform.system()
        self._wpisy: dict[str, WpisLaunchd] = {}
        self._historia: dict[str, list[Przebieg]] = {}
        self._ostatnie_odczyty: dict[str, _ZapamietanyOdczyt] = {}
        self._stany_uslug: dict[str, StanUslugiLaunchd] = {}

    def dostepne(self) -> bool:
        return self._system == "Darwin"

    def _wczytaj_wpisy(self) -> list[WpisLaunchd]:
        if not self._katalog.is_dir():
            self._wpisy = {}
            return []
        wpisy = [
            wpis
            for sciezka in sorted(self._katalog.glob("*.plist"))
            if sciezka.is_file() and (wpis := wczytaj_plik_plist(sciezka)) is not None
        ]
        self._wpisy = {f"{PREFIKS_ID}{w.etykieta}": w for w in wpisy}
        return wpisy

    def automaty(self) -> list[Automat]:
        wynik: list[Automat] = []
        for wpis in self._wczytaj_wpisy():
            rodzaj: Rodzaj = "ciagly" if wpis.ciagly else "porowy"
            wynik.append(
                Automat(
                    id=f"{PREFIKS_ID}{wpis.etykieta}",
                    maszyna=self._maszyna,
                    zrodlo="launchd",
                    nazwa=wpis.etykieta,
                    polecenie=wpis.polecenie,
                    harmonogram_slowami=opis_harmonogramu(
                        kalendarz=wpis.kalendarz,
                        interwal=wpis.interwal,
                        ciagly=wpis.ciagly,
                        przy_logowaniu=wpis.przy_logowaniu,
                    ),
                    rodzaj=rodzaj,
                    wstrzymany=wpis.wstrzymany,
                )
            )
        return wynik

    def _etykieta(self, automat: Automat) -> str:
        if wpis := self._wpisy.get(automat.id):
            return wpis.etykieta
        if automat.id.startswith(PREFIKS_ID):
            return automat.id.removeprefix(PREFIKS_ID)
        return automat.nazwa

    def _odczytaj_launchctl(self, etykieta: str) -> OdczytLaunchctl:
        uid = self._uid if self._uid is not None else _domyslny_uid()
        if uid is None:
            return OdczytLaunchctl(zaladowany=False)
        self._uid = uid
        wynik = self._polecenia.uruchom(["launchctl", "print", f"gui/{uid}/{etykieta}"])
        if wynik.kod != 0:
            return OdczytLaunchctl(zaladowany=False)
        return parsuj_wydruk_launchctl(wynik.wyjscie)

    def _aktualizuj_ciagly(
        self, automat: Automat, odczyt: OdczytLaunchctl, teraz: datetime
    ) -> StanUslugiLaunchd:
        chodzi = odczyt.zaladowany and (
            odczyt.stan == "running"
            or (odczyt.pid is not None and odczyt.stan not in STANY_STOJACE)
        )
        pid = odczyt.pid if chodzi else None
        pop = self._stany_uslug.get(automat.id)

        if chodzi:
            ten_sam = pop is not None and pop.stan == "chodzi" and pop.pid == pid
            od_kiedy: datetime | None = pop.od_kiedy if ten_sam and pop else teraz
            restarty = pop.restarty if ten_sam and pop else (0 if pop is None else pop.restarty + 1)
            nowy = not ten_sam
        else:
            od_kiedy = None
            restarty = pop.restarty if pop else 0
            nowy = (
                pop is None
                or pop.stan == "chodzi"
                or odczyt.ostatni_kod != pop.ostatni_kod
                or (odczyt.uruchomienia is not None and odczyt.uruchomienia != pop.uruchomienia)
            )

        stan_uslugi = StanUslugiLaunchd(
            stan="chodzi" if chodzi else "stoi",
            pid=pid,
            od=od_kiedy,
            restarty=restarty,
            ostatni_kod=odczyt.ostatni_kod,
            stan_launchd=odczyt.stan,
            uruchomienia=odczyt.uruchomienia,
        )
        self._stany_uslug[automat.id] = stan_uslugi

        if nowy:
            przebieg = Przebieg(
                automat_id=automat.id,
                start=teraz,
                wynik="udany" if chodzi else "blad",
                kod=odczyt.ostatni_kod,
                powod=(f"PID {pid}" if pid is not None else None)
                if chodzi
                else _powod_postoju(odczyt),
            )
            self._historia.setdefault(automat.id, []).append(przebieg)
        return stan_uslugi

    def _aktualizuj_porowy(
        self, automat: Automat, odczyt: OdczytLaunchctl, teraz: datetime
    ) -> StanUslugiLaunchd:
        chodzi = odczyt.zaladowany and odczyt.stan == "running"
        stan_uslugi = StanUslugiLaunchd(
            stan="chodzi" if chodzi else "stoi",
            pid=odczyt.pid if chodzi else None,
            od=teraz if chodzi else None,
            restarty=0,
            ostatni_kod=odczyt.ostatni_kod,
            stan_launchd=odczyt.stan,
            uruchomienia=odczyt.uruchomienia,
        )
        self._stany_uslug[automat.id] = stan_uslugi
        if not odczyt.zaladowany:
            return stan_uslugi

        pop = self._ostatnie_odczyty.get(automat.id)
        if odczyt.ostatni_kod is None and odczyt.sygnal is None:
            if odczyt.stan == "running" and (
                pop is None
                or pop.pid != odczyt.pid
                or (odczyt.uruchomienia is not None and pop.uruchomienia != odczyt.uruchomienia)
                or (odczyt.uruchomienia is None and pop.czas != teraz)
            ):
                self._historia.setdefault(automat.id, []).append(
                    Przebieg(automat_id=automat.id, start=teraz, wynik="ruszyl", kod=None)
                )
                self._ostatnie_odczyty[automat.id] = _ZapamietanyOdczyt(
                    None, teraz, odczyt.uruchomienia, None, odczyt.pid
                )
            return stan_uslugi

        if pop is None or odczyt.ostatni_kod != pop.ostatni_kod or odczyt.sygnal != pop.sygnal:
            zmiana = True
        elif odczyt.uruchomienia is not None and pop.uruchomienia is not None:
            zmiana = odczyt.uruchomienia != pop.uruchomienia
        else:
            zmiana = teraz != pop.czas

        if zmiana:
            udany = odczyt.ostatni_kod == 0 and odczyt.sygnal is None
            wynik: Wynik = "udany" if udany else "blad"
            self._historia.setdefault(automat.id, []).append(
                Przebieg(
                    automat_id=automat.id,
                    start=teraz,
                    wynik=wynik,
                    kod=odczyt.ostatni_kod,
                    powod=None if udany else _powod_bledu(odczyt),
                )
            )
            self._ostatnie_odczyty[automat.id] = _ZapamietanyOdczyt(
                odczyt.ostatni_kod, teraz, odczyt.uruchomienia, odczyt.sygnal, odczyt.pid
            )
        return stan_uslugi

    def _odczytaj_i_aktualizuj(self, automat: Automat) -> StanUslugiLaunchd:
        odczyt = self._odczytaj_launchctl(self._etykieta(automat))
        teraz = self._zegar.teraz()
        if automat.rodzaj == "ciagly":
            return self._aktualizuj_ciagly(automat, odczyt, teraz)
        return self._aktualizuj_porowy(automat, odczyt, teraz)

    def stan_uslugi(self, automat: Automat) -> StanUslugiLaunchd:
        """Zwraca bieżący stan usługi (chodzi/stoi z PID i czasem działania)."""
        return self._odczytaj_i_aktualizuj(automat)

    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]:
        self._odczytaj_i_aktualizuj(automat)
        return [p for p in self._historia.get(automat.id, []) if p.start >= od]

    def nastepny(self, automat: Automat) -> datetime | None:
        if automat.wstrzymany or automat.rodzaj == "ciagly":
            return None
        wpis = self._wpisy.get(automat.id)
        if wpis is None:
            self._wczytaj_wpisy()
            wpis = self._wpisy.get(automat.id)
        if wpis is None or wpis.wstrzymany or wpis.ciagly:
            return None
        teraz = self._zegar.teraz()
        historia = self._historia.get(automat.id, [])
        ostatni = historia[-1].start if historia else None
        kandydaci = [
            t
            for t in (
                nastepny_termin_kalendarza(wpis.kalendarz, teraz),
                nastepny_termin_interwalu(wpis.interwal, teraz, ostatni),
            )
            if t is not None
        ]
        return min(kandydaci) if kandydaci else None
