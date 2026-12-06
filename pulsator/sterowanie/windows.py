"""Sterowanie zadaniem Harmonogramu Windows: schtasks /run, /change /disable i /change /enable."""

from dataclasses import dataclass

from pulsator.model import Automat
from pulsator.sterowanie import wykonaj
from pulsator.system import Polecenia
from pulsator.zrodla.harmonogram_windows import KODOWANIE_KONSOLI


@dataclass
class SterownikWindows:
    polecenia: Polecenia

    def _schtasks(self, akcja: str, automat: Automat, *dalej: str) -> None:
        nazwa = automat.id.removeprefix("harmonogram:")
        wykonaj(self.polecenia, ["schtasks", akcja, "/tn", nazwa, *dalej], KODOWANIE_KONSOLI)

    def uruchom(self, automat: Automat) -> None:
        self._schtasks("/run", automat)

    def wstrzymaj(self, automat: Automat) -> None:
        self._schtasks("/change", automat, "/disable")

    def wznow(self, automat: Automat) -> None:
        self._schtasks("/change", automat, "/enable")
