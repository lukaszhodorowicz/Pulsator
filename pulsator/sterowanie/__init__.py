"""Przyciski Uruchom teraz, Wstrzymaj i Wznów: interfejs sterownika i wybór sterownika po źródle."""

from collections.abc import Callable, Mapping
from typing import Protocol

from pulsator.harmonogram import BladHarmonogramu, Harmonogram
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.system import Polecenia, WynikPolecenia
from pulsator.zegar import Zegar


class BladSterowania(Exception):
    """Polecenie systemu nie zmieniło automatu; treść trafia do panelu."""


class Sterownik(Protocol):
    def uruchom(self, automat: Automat) -> None: ...
    def wstrzymaj(self, automat: Automat) -> None: ...
    def wznow(self, automat: Automat) -> None: ...


def wykonaj(
    polecenia: Polecenia, polecenie: list[str], kodowanie: str | None = None
) -> WynikPolecenia:
    """Uruchamia polecenie; kod inny niż 0 daje BladSterowania z wydrukiem błędu."""
    wynik = polecenia.uruchom(polecenie, kodowanie)
    if wynik.kod != 0:
        blad = (wynik.blad or wynik.wyjscie).strip() or str(wynik.kod)
        tekst = napisy()["sterowanie_blad"].format(polecenie=" ".join(polecenie), blad=blad)
        raise BladSterowania(tekst)
    return wynik


class SterownikPulsatora:
    """Automaty założone w panelu: wszystko robi Harmonogram, który je zapisał."""

    def __init__(self, harmonogram: Harmonogram) -> None:
        self.harmonogram = harmonogram

    def uruchom(self, automat: Automat) -> None:
        self._wykonaj(self.harmonogram.uruchom_teraz, automat.id)

    def wstrzymaj(self, automat: Automat) -> None:
        self._wykonaj(self.harmonogram.wstrzymaj, automat.id)

    def wznow(self, automat: Automat) -> None:
        self._wykonaj(self.harmonogram.wznow, automat.id)

    @staticmethod
    def _wykonaj(akcja: Callable[[str], None], automat_id: str) -> None:
        """Błąd harmonogramu trafia do panelu jako BladSterowania, a nie jako błąd serwera."""
        try:
            akcja(automat_id)
        except BladHarmonogramu as blad:
            raise BladSterowania(str(blad)) from blad


def domyslne_sterowniki(
    polecenia: Polecenia,
    zegar: Zegar,
    harmonogram: Harmonogram | None = None,
    program: str | None = None,
) -> Mapping[str, Sterownik]:
    """Sterownik dla każdego źródła; bez Harmonogramu automaty Pulsatora nie mają sterownika.

    `program` to pełna ścieżka `pulsator` do wierszy crona z nakładką.
    """
    from pulsator.sterowanie.cron import SterownikCron
    from pulsator.sterowanie.launchd import SterownikLaunchd
    from pulsator.sterowanie.systemd import SterownikSystemd
    from pulsator.sterowanie.windows import SterownikWindows

    sterowniki: dict[str, Sterownik] = {
        "cron": SterownikCron(polecenia, zegar, program=program),
        "systemd": SterownikSystemd(polecenia),
        "launchd": SterownikLaunchd(polecenia),
        "harmonogram": SterownikWindows(polecenia),
    }
    if harmonogram is not None:
        sterowniki["pulsator"] = SterownikPulsatora(harmonogram)
    return sterowniki
