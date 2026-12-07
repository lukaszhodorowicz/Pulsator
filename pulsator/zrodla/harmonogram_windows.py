"""Źródło automatów z Harmonogramu zadań Windows: `schtasks /query /fo csv /v` po pozycji."""

import csv
import io
import platform
from dataclasses import dataclass, field
from datetime import datetime, tzinfo

from pulsator.model import Automat, Przebieg, Wynik
from pulsator.system import Polecenia

SCHTASKS = ["schtasks", "/query", "/fo", "csv", "/v"]
KODOWANIE_KONSOLI = "oem"
FOLDER_SYSTEMU = "\\microsoft\\"

# Kolumny wydruku /v po pozycji: kolejność jest ta sama w każdej wersji językowej Windows,
# a nagłówki są tłumaczone, więc nie zależymy od ich treści.
NAZWA, NASTEPNY, STATUS, OSTATNI, WYNIK, AUTOR, POLECENIE = 1, 2, 3, 5, 6, 7, 8
STAN, JAKO, TYP, GODZINA = 11, 14, 18, 19
MIN_KOLUMN = GODZINA + 1

WYLACZONE = {"disabled", "wyłączone", "wyłączony", "wyłączona", "wyłączono"}
FORMATY_CZASU = (
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %H:%M:%S",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%Y-%m-%d %H:%M:%S",
)
NIGDY_DO_ROKU = 2000  # „11/30/1999 12:00:00 AM” znaczy, że zadanie jeszcze nie ruszyło
TRWA = 0x41301  # SCHED_S_TASK_RUNNING
NIE_RUSZYLO = 0x41303  # SCHED_S_TASK_HAS_NOT_RUN


@dataclass
class Zadanie:
    """Jedno zadanie z wydruku schtasks (wiele wyzwalaczy = jeden wpis z kilkoma porami)."""

    automat: Automat
    nastepny: datetime | None
    ostatni: datetime | None
    kod: int | None


def _nazwa_konta(konto: str) -> str:
    """Konto bez domeny i komputera, bez wielkości liter: „PC\\Żaneta” → „żaneta”."""
    return konto.strip().rsplit("\\", 1)[-1].casefold()


def _kod(tekst: str) -> int | None:
    tekst = tekst.strip()
    try:
        return int(tekst, 16) if tekst.lower().startswith("0x") else int(tekst)
    except ValueError:
        return None


def _wynik(kod: int) -> Wynik:
    if kod == 0:
        return "udany"
    return "ruszyl" if kod == TRWA else "blad"


@dataclass
class ZrodloHarmonogramWindows:
    """Zadania Harmonogramu, których autorem albo kontem uruchamiającym jest bieżący użytkownik.

    Harmonogram trzyma tylko ostatnie uruchomienie, więc historia powstaje jak w launchd:
    każda zmiana Last Run Time między odczytami daje nowy przebieg.
    """

    polecenia: Polecenia
    maszyna: str
    uzytkownik: str | None = None
    strefa: tzinfo | None = None
    system: str | None = None
    _zadania: dict[str, Zadanie] | None = None
    _historia: dict[str, list[Przebieg]] = field(default_factory=dict)

    def dostepne(self) -> bool:
        return (self.system or platform.system()) == "Windows"

    def automaty(self) -> list[Automat]:
        zadania = self._odczytaj()
        return [z.automat for z in zadania.values()]

    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]:
        if self._zadania is None:
            self._odczytaj()
        return [p for p in self._historia.get(automat.id, []) if p.start >= od]

    def nastepny(self, automat: Automat) -> datetime | None:
        zadania = self._zadania if self._zadania is not None else self._odczytaj()
        zadanie = zadania.get(automat.id)
        return zadanie.nastepny if zadanie else None

    def trwajace(self) -> dict[str, datetime | None]:
        """Zadania, które właśnie pracują (Last Result = 0x41301), z chwilą startu przebiegu."""
        return {i: z.ostatni for i, z in self._odczytaj().items() if z.kod == TRWA}

    def _konto(self) -> str:
        if self.uzytkownik is None:
            wynik = self.polecenia.uruchom(["whoami"], KODOWANIE_KONSOLI)
            self.uzytkownik = wynik.wyjscie.strip() if wynik.kod == 0 else ""
        return _nazwa_konta(self.uzytkownik)

    def _chwila(self, tekst: str) -> datetime | None:
        """Czas lokalny z wydruku (format zależny od języka); „N/A”, „Nie dotyczy” → None."""
        tekst = " ".join(tekst.split())
        for wzor in FORMATY_CZASU:
            try:
                chwila = datetime.strptime(tekst, wzor)
            except ValueError:
                continue
            if chwila.year < NIGDY_DO_ROKU:
                return None
            return chwila.replace(tzinfo=self.strefa) if self.strefa else chwila.astimezone()
        return None

    def _odczytaj(self) -> dict[str, Zadanie]:
        if not self.dostepne():
            return {}
        wynik = self.polecenia.uruchom(SCHTASKS, KODOWANIE_KONSOLI)
        if wynik.kod != 0:
            self._zadania = {}
            return self._zadania
        zadania = self._rozbierz(wynik.wyjscie)
        for zadanie in zadania.values():
            self._dopisz_przebieg(zadanie)
        self._zadania = zadania
        return zadania

    def _rozbierz(self, wyjscie: str) -> dict[str, Zadanie]:
        konto = self._konto()
        zadania: dict[str, Zadanie] = {}
        naglowek: list[str] | None = None
        for wiersz in csv.reader(io.StringIO(wyjscie.lstrip("﻿"))):
            if len(wiersz) < MIN_KOLUMN:
                continue
            if naglowek is None:
                naglowek = wiersz
                continue
            if wiersz == naglowek:  # nagłówek powtarza się przed każdym folderem
                continue
            nazwa = wiersz[NAZWA].strip()
            if FOLDER_SYSTEMU in nazwa.casefold() or not nazwa:
                continue
            if konto not in (_nazwa_konta(wiersz[AUTOR]), _nazwa_konta(wiersz[JAKO])):
                continue
            pora = " ".join(p for p in (wiersz[TYP].strip(), wiersz[GODZINA].strip()) if p)
            ident = f"harmonogram:{nazwa}"
            if ident in zadania:
                self._dodaj_pore(zadania[ident], pora, self._chwila(wiersz[NASTEPNY]))
                continue
            stany = {wiersz[STAN].strip().casefold(), wiersz[STATUS].strip().casefold()}
            automat = Automat(
                id=ident,
                maszyna=self.maszyna,
                zrodlo="harmonogram",
                nazwa=nazwa,
                polecenie=wiersz[POLECENIE].strip(),
                harmonogram_slowami=pora,
                wstrzymany=bool(stany & WYLACZONE),
            )
            zadania[ident] = Zadanie(
                automat,
                self._chwila(wiersz[NASTEPNY]),
                self._chwila(wiersz[OSTATNI]),
                _kod(wiersz[WYNIK]),
            )
        return zadania

    @staticmethod
    def _dodaj_pore(zadanie: Zadanie, pora: str, nastepny: datetime | None) -> None:
        """Kolejny wyzwalacz tego samego zadania: dopisz porę, następny = najbliższy."""
        if pora and pora not in zadanie.automat.harmonogram_slowami:
            zadanie.automat.harmonogram_slowami += f"; {pora}"
        if nastepny and (zadanie.nastepny is None or nastepny < zadanie.nastepny):
            zadanie.nastepny = nastepny

    def _dopisz_przebieg(self, zadanie: Zadanie) -> None:
        if zadanie.ostatni is None or zadanie.kod is None or zadanie.kod == NIE_RUSZYLO:
            return
        historia = self._historia.setdefault(zadanie.automat.id, [])
        wynik = _wynik(zadanie.kod)
        kod = None if wynik == "ruszyl" else zadanie.kod
        if historia and historia[-1].start == zadanie.ostatni:
            historia[-1].wynik, historia[-1].kod = wynik, kod  # ten sam przebieg, nowy wynik
            return
        historia.append(Przebieg(zadanie.automat.id, zadanie.ostatni, wynik, kod=kod))
