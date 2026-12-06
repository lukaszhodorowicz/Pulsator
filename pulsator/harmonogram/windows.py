"""Harmonogram oparty o Harmonogram zadań Windows (`schtasks`)."""

import platform

from pulsator.harmonogram.pora import (
    BladHarmonogramu,
    Pora,
    klucz_wpisu_automatu,
    sprawdz_automat_pulsatora,
    sprawdz_id_automatu,
)
from pulsator.model import Automat
from pulsator.system import Polecenia, SystemowePolecenia

FOLDER_PULSATORA = "\\Pulsator\\"
KODOWANIE_KONSOLI = "oem"


class HarmonogramWindows:
    """Zapisuje automaty Pulsatora jako zadania \\Pulsator\\<id> przez `schtasks`."""

    def __init__(
        self,
        polecenia: Polecenia | None = None,
        system: str | None = None,
        polecenie_pulsatora: str = "pulsator",
    ) -> None:
        self._polecenia: Polecenia = polecenia or SystemowePolecenia()
        self._system = system if system is not None else platform.system()
        self._polecenie_pulsatora = polecenie_pulsatora

    def dostepne(self) -> bool:
        return self._system == "Windows"

    def nazwa_zadania(self, automat_id: str) -> str:
        return f"{FOLDER_PULSATORA}{klucz_wpisu_automatu(automat_id)}"

    def _polecenie_zadania(self, automat_id: str) -> str:
        pelne_id = sprawdz_id_automatu(automat_id)
        program = (
            f'"{self._polecenie_pulsatora}"'
            if " " in self._polecenie_pulsatora
            else self._polecenie_pulsatora
        )
        return f"{program} uruchom {pelne_id}"

    def _wykonaj(self, polecenie: list[str]) -> None:
        wynik = self._polecenia.uruchom(polecenie, kodowanie=KODOWANIE_KONSOLI)
        if wynik.kod != 0:
            szczegoly = wynik.blad.strip() or wynik.wyjscie.strip()
            raise BladHarmonogramu(szczegoly or f"schtasks zwrócił kod {wynik.kod}")

    def zapisz(self, automat: Automat, pora: Pora | None = None) -> None:
        sprawdz_automat_pulsatora(automat)
        pora_wpisu = pora if pora is not None else Pora.z_opisu(automat.harmonogram_slowami)
        polecenie = [
            "schtasks",
            "/create",
            "/f",
            "/tn",
            self.nazwa_zadania(automat.id),
            "/tr",
            self._polecenie_zadania(automat.id),
            *pora_wpisu.na_schtasks(),
        ]
        self._wykonaj(polecenie)
        if automat.wstrzymany:
            self.wstrzymaj(automat.id)

    def usun(self, automat_id: str) -> None:
        self._wykonaj(["schtasks", "/delete", "/tn", self.nazwa_zadania(automat_id), "/f"])

    def wstrzymaj(self, automat_id: str) -> None:
        self._wykonaj(["schtasks", "/change", "/tn", self.nazwa_zadania(automat_id), "/disable"])

    def wznow(self, automat_id: str) -> None:
        self._wykonaj(["schtasks", "/change", "/tn", self.nazwa_zadania(automat_id), "/enable"])

    def uruchom_teraz(self, automat_id: str) -> None:
        self._wykonaj(["schtasks", "/run", "/tn", self.nazwa_zadania(automat_id)])
