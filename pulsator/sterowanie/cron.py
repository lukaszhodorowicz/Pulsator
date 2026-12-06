"""Sterowanie wpisem crona: uruchom przez nakładkę w tle, wstrzymaj i wznów przez kopię crontaba."""

import sys
from collections.abc import Callable
from pathlib import Path

from pulsator.baza import domyslna_sciezka
from pulsator.harmonogram import sciezka_pulsatora
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.sciezka_nakladki import wiersz_z_pelna_sciezka
from pulsator.sterowanie import BladSterowania, wykonaj
from pulsator.system import Polecenia
from pulsator.zegar import Zegar
from pulsator.zrodla.cron import ZrodloCron

DOPISEK = " # pulsator-wstrzymany"
# $0 = interpreter Pythona, $1 = id automatu; nohup i & zwalniają panel od razu.
W_TLE = 'nohup "$0" -m pulsator uruchom "$1" >/dev/null 2>&1 &'
PLIK_NOWY = "crontab-nowy.txt"


def domyslny_katalog_kopii() -> Path:
    return domyslna_sciezka().parent / "kopie-crontaba"


class SterownikCron:
    """Zmienia tylko wiersz wskazanego automatu; przed zapisem zostawia kopię starego crontaba."""

    def __init__(
        self,
        polecenia: Polecenia,
        zegar: Zegar,
        katalog_kopii: Path | None = None,
        python: str | None = None,
        uzytkownik: str | None = None,
        program: str | None = None,
    ) -> None:
        """`program` to pełna ścieżka `pulsator` dla wierszy z nakładką (cron nie zna PATH)."""
        self.polecenia = polecenia
        self.zegar = zegar
        self.katalog_kopii = katalog_kopii or domyslny_katalog_kopii()
        self.python = python or sys.executable
        self.program = program or sciezka_pulsatora(self.python)
        self._zrodlo = ZrodloCron(polecenia, zegar, maszyna="-", uzytkownik=uzytkownik)

    def polecenie_w_tle(self, automat: Automat) -> list[str]:
        return ["sh", "-c", W_TLE, self.python, automat.id]

    def uruchom(self, automat: Automat) -> None:
        wykonaj(self.polecenia, self.polecenie_w_tle(automat))

    def wstrzymaj(self, automat: Automat) -> None:
        def zakomentuj(wiersz: str) -> str | None:
            if not self._to_ten(wiersz, automat):
                return None
            return f"#{wiersz_z_pelna_sciezka(wiersz, self.program)}{DOPISEK}"

        self._zmien(zakomentuj)

    def wznow(self, automat: Automat) -> None:
        def przywroc(wiersz: str) -> str | None:
            if not (wiersz.startswith("#") and wiersz.endswith(DOPISEK)):
                return None
            pierwotny = wiersz[1 : -len(DOPISEK)]
            if not self._to_ten(pierwotny, automat):
                return None
            return wiersz_z_pelna_sciezka(pierwotny, self.program)

        self._zmien(przywroc)

    def _to_ten(self, wiersz: str, automat: Automat) -> bool:
        znaleziony = self._zrodlo.automat_z_wiersza(wiersz)
        return znaleziony is not None and znaleziony.id == automat.id

    def _odczytaj(self) -> str:
        wynik = self.polecenia.uruchom(["crontab", "-l"])
        if wynik.kod == 0:
            return wynik.wyjscie
        if "no crontab" in wynik.blad.lower():
            return ""
        return wykonaj(self.polecenia, ["crontab", "-l"]).wyjscie  # zgłasza błąd odczytu

    def _zmien(self, przerob: Callable[[str], str | None]) -> None:
        """Przerabia pasujące wiersze; zapisuje kopię starego i instaluje nowy crontab z pliku."""
        stary = self._odczytaj()
        wiersze: list[str] = []
        trafione = 0
        for wiersz in stary.splitlines():
            nowy = przerob(wiersz)
            trafione += nowy is not None
            wiersze.append(wiersz if nowy is None else nowy)
        if not trafione:
            raise BladSterowania(napisy()["sterowanie_brak_wpisu"])
        self.katalog_kopii.mkdir(parents=True, exist_ok=True)
        znacznik = self.zegar.teraz().strftime("%Y%m%d-%H%M%S")
        (self.katalog_kopii / f"crontab-{znacznik}.txt").write_text(stary, encoding="utf-8")
        plik = self.katalog_kopii / PLIK_NOWY
        plik.write_text("\n".join(wiersze) + "\n", encoding="utf-8")
        wykonaj(self.polecenia, ["crontab", str(plik)])
