"""Harmonogram tworzony dopiero przy pierwszej akcji panelu, a nie przy jego starcie."""

from collections.abc import Callable

from pulsator.harmonogram import Harmonogram
from pulsator.model import Automat


class LeniwyHarmonogram:
    """Tworzy domyślny harmonogram systemu dopiero przy pierwszej akcji, nie przy starcie."""

    def __init__(self, buduj: Callable[[], Harmonogram]) -> None:
        self._buduj = buduj
        self._cel: Harmonogram | None = None

    def _daj(self) -> Harmonogram:
        if self._cel is None:
            self._cel = self._buduj()
        return self._cel

    def zapisz(self, automat: Automat) -> None:
        self._daj().zapisz(automat)

    def usun(self, automat_id: str) -> None:
        self._daj().usun(automat_id)

    def wstrzymaj(self, automat_id: str) -> None:
        self._daj().wstrzymaj(automat_id)

    def wznow(self, automat_id: str) -> None:
        self._daj().wznow(automat_id)

    def uruchom_teraz(self, automat_id: str) -> None:
        self._daj().uruchom_teraz(automat_id)
