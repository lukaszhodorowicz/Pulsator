"""Harmonogram oparty o crontab użytkownika (Linux i Mac bez launchd)."""

import shlex
from pathlib import Path

from pulsator.baza import domyslna_sciezka
from pulsator.harmonogram.pora import (
    BladHarmonogramu,
    Pora,
    klucz_wpisu_automatu,
    sprawdz_automat_pulsatora,
    sprawdz_id_automatu,
)
from pulsator.model import Automat
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.zegar import SystemowyZegar, Zegar

PREFIKS_WSTRZYMANIA = "# pulsator-wstrzymany: "


def _znacznik(automat_id: str) -> str:
    return f"# pulsator:{klucz_wpisu_automatu(automat_id)}"


def _wiersz_automatu(wiersz: str, automat_id: str) -> bool:
    """Czy wiersz należy do wskazanego automatu Pulsatora (aktywny albo wstrzymany)."""
    czysty = wiersz.strip()
    koniec = f" {_znacznik(automat_id)}"
    if not czysty.endswith(koniec):
        return False
    return not czysty.startswith("#") or czysty.startswith(PREFIKS_WSTRZYMANIA)


def _zbuduj_wiersz(wzor: str, automat_id: str, pulsator: str, wstrzymany: bool) -> str:
    polecenie = shlex.join([pulsator, "uruchom", automat_id])
    aktywny = f"{wzor} {polecenie} {_znacznik(automat_id)}"
    return f"{PREFIKS_WSTRZYMANIA}{aktywny}" if wstrzymany else aktywny


# Przebieg trwa do godziny, więc idzie w tle i nie trzyma zapytania panelu.
URUCHOM_W_TLE = 'nohup "$0" uruchom "$1" >/dev/null 2>&1 &'


class HarmonogramCron:
    """Zapisuje automaty Pulsatora w crontabie przez kopię i podmianę tylko własnych wierszy."""

    def __init__(
        self,
        polecenia: Polecenia | None = None,
        zegar: Zegar | None = None,
        katalog_kopii: Path | None = None,
        polecenie_pulsatora: str = "pulsator",
    ) -> None:
        self._polecenia: Polecenia = polecenia or SystemowePolecenia()
        self._zegar: Zegar = zegar or SystemowyZegar()
        self._katalog_kopii = katalog_kopii or (domyslna_sciezka().parent / "kopie-crontab")
        self._polecenie_pulsatora = polecenie_pulsatora

    def dostepne(self) -> bool:
        wynik = self._polecenia.uruchom(["crontab", "-l"])
        return wynik.kod == 0 or "no crontab" in wynik.blad.lower()

    def _odczytaj_crontab(self) -> str:
        wynik = self._polecenia.uruchom(["crontab", "-l"])
        if wynik.kod == 0:
            return wynik.wyjscie
        if "no crontab" in wynik.blad.lower():
            return ""
        raise BladHarmonogramu(wynik.blad or f"crontab -l zwrócił kod {wynik.kod}")

    def _zapisz_kopie(self, tresc: str) -> Path:
        self._katalog_kopii.mkdir(parents=True, exist_ok=True)
        znacznik = self._zegar.teraz().strftime("%Y%m%d-%H%M%S")
        sciezka = self._katalog_kopii / f"crontab-{znacznik}.bak"
        numer = 1
        while sciezka.exists():
            sciezka = self._katalog_kopii / f"crontab-{znacznik}-{numer}.bak"
            numer += 1
        sciezka.write_text(tresc, encoding="utf-8")
        return sciezka

    def _zapisz_crontab(self, stary: str, wiersze: list[str]) -> None:
        self._zapisz_kopie(stary)
        nowy = "\n".join(wiersze) + "\n" if wiersze else ""
        wynik = self._polecenia.uruchom(["crontab", "-"], wejscie=nowy)
        if wynik.kod != 0:
            raise BladHarmonogramu(wynik.blad or f"crontab - zwrócił kod {wynik.kod}")

    def zapisz(self, automat: Automat, pora: Pora | None = None) -> None:
        sprawdz_automat_pulsatora(automat)
        pora_wpisu = pora if pora is not None else Pora.z_opisu(automat.harmonogram_slowami)
        nowy_wiersz = _zbuduj_wiersz(
            pora_wpisu.na_cron(), automat.id, self._polecenie_pulsatora, automat.wstrzymany
        )
        stary = self._odczytaj_crontab()
        nowe: list[str] = []
        podmieniony = False
        for wiersz in stary.splitlines():
            if _wiersz_automatu(wiersz, automat.id):
                if not podmieniony:
                    nowe.append(nowy_wiersz)
                    podmieniony = True
            else:
                nowe.append(wiersz)
        if not podmieniony:
            nowe.append(nowy_wiersz)
        self._zapisz_crontab(stary, nowe)

    def usun(self, automat_id: str) -> None:
        sprawdz_id_automatu(automat_id)
        stary = self._odczytaj_crontab()
        wiersze = stary.splitlines()
        nowe = [w for w in wiersze if not _wiersz_automatu(w, automat_id)]
        if len(nowe) == len(wiersze):
            return
        self._zapisz_crontab(stary, nowe)

    def wstrzymaj(self, automat_id: str) -> None:
        sprawdz_id_automatu(automat_id)
        stary = self._odczytaj_crontab()
        wiersze = stary.splitlines()
        znaleziono = False
        zmiana = False
        nowe: list[str] = []
        for wiersz in wiersze:
            if _wiersz_automatu(wiersz, automat_id):
                znaleziono = True
                if not wiersz.lstrip().startswith(PREFIKS_WSTRZYMANIA):
                    nowe.append(f"{PREFIKS_WSTRZYMANIA}{wiersz}")
                    zmiana = True
                else:
                    nowe.append(wiersz)
            else:
                nowe.append(wiersz)
        if not znaleziono:
            raise BladHarmonogramu(f"brak wpisu {_znacznik(automat_id)} w crontabie")
        if zmiana:
            self._zapisz_crontab(stary, nowe)

    def wznow(self, automat_id: str) -> None:
        sprawdz_id_automatu(automat_id)
        stary = self._odczytaj_crontab()
        wiersze = stary.splitlines()
        znaleziono = False
        zmiana = False
        nowe: list[str] = []
        for wiersz in wiersze:
            if _wiersz_automatu(wiersz, automat_id):
                znaleziono = True
                czysty = wiersz.lstrip()
                if czysty.startswith(PREFIKS_WSTRZYMANIA):
                    nowe.append(czysty.removeprefix(PREFIKS_WSTRZYMANIA))
                    zmiana = True
                else:
                    nowe.append(wiersz)
            else:
                nowe.append(wiersz)
        if not znaleziono:
            raise BladHarmonogramu(f"brak wpisu {_znacznik(automat_id)} w crontabie")
        if zmiana:
            self._zapisz_crontab(stary, nowe)

    def uruchom_teraz(self, automat_id: str) -> None:
        sprawdz_id_automatu(automat_id)
        wynik = self._polecenia.uruchom(
            ["sh", "-c", URUCHOM_W_TLE, self._polecenie_pulsatora, automat_id]
        )
        if wynik.kod != 0:
            raise BladHarmonogramu(wynik.blad or f"uruchomienie zwróciło kod {wynik.kod}")
