"""Sterowanie zadaniem Harmonogramu Windows: run, disable, enable i usuwanie z kopią XML."""

import re
from pathlib import Path

from pulsator.baza import domyslna_sciezka
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.sterowanie import BladSterowania, unikalny_plik, wykonaj
from pulsator.system import Polecenia
from pulsator.zegar import SystemowyZegar, Zegar
from pulsator.zrodla.harmonogram_windows import FOLDER_SYSTEMU, KODOWANIE_KONSOLI

NIEBEZPIECZNE = re.compile(r"[^A-Za-z0-9._-]+")


def domyslny_katalog_kopii() -> Path:
    return domyslna_sciezka().parent / "kopie-harmonogram"


class SterownikWindows:
    def __init__(
        self,
        polecenia: Polecenia,
        zegar: Zegar | None = None,
        katalog_kopii: Path | None = None,
    ) -> None:
        self.polecenia = polecenia
        self.zegar: Zegar = zegar or SystemowyZegar()
        self.katalog_kopii = katalog_kopii or domyslny_katalog_kopii()

    def _schtasks(self, akcja: str, automat: Automat, *dalej: str) -> None:
        nazwa = automat.id.removeprefix("harmonogram:")
        wykonaj(self.polecenia, ["schtasks", akcja, "/tn", nazwa, *dalej], KODOWANIE_KONSOLI)

    def uruchom(self, automat: Automat) -> None:
        self._schtasks("/run", automat)

    def wstrzymaj(self, automat: Automat) -> None:
        self._schtasks("/change", automat, "/disable")

    def wznow(self, automat: Automat) -> None:
        self._schtasks("/change", automat, "/enable")

    def usun(self, automat: Automat) -> None:
        """Eksportuje definicję zadania do XML w katalogu kopii, potem woła schtasks /delete."""
        nazwa = automat.id.removeprefix("harmonogram:")
        if FOLDER_SYSTEMU in nazwa.casefold():
            raise BladSterowania(napisy()["usun_poza_katalogiem"], kod_http=403)
        wynik = wykonaj(
            self.polecenia, ["schtasks", "/query", "/tn", nazwa, "/xml"], KODOWANIE_KONSOLI
        )
        znacznik = self.zegar.teraz().strftime("%Y%m%d-%H%M%S")
        bezpieczna = NIEBEZPIECZNE.sub("_", nazwa).strip("_") or "zadanie"
        kopia = unikalny_plik(self.katalog_kopii, f"{znacznik}-{bezpieczna}", ".xml")
        kopia.write_text(wynik.wyjscie, encoding="utf-8")
        wykonaj(self.polecenia, ["schtasks", "/delete", "/tn", nazwa, "/f"], KODOWANIE_KONSOLI)
