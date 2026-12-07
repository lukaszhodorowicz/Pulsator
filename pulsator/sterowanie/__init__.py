"""Przyciski Uruchom teraz, Wstrzymaj, Wznów i Usuń: interfejs sterownika i wybór po źródle."""

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol

from pulsator.harmonogram import BladHarmonogramu, Harmonogram
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.system import Polecenia, WynikPolecenia
from pulsator.zegar import Zegar


class BladSterowania(Exception):
    """Polecenie systemu nie zmieniło automatu; treść trafia do panelu."""

    def __init__(self, komunikat: str, kod_http: int = 502) -> None:
        super().__init__(komunikat)
        self.kod_http = kod_http


class Sterownik(Protocol):
    def uruchom(self, automat: Automat) -> None: ...
    def wstrzymaj(self, automat: Automat) -> None: ...
    def wznow(self, automat: Automat) -> None: ...
    def usun(self, automat: Automat) -> None: ...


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


def unikalny_plik(katalog: Path, rdzen: str, rozszerzenie: str = "") -> Path:
    """Ścieżka nieistniejącego pliku w `katalog`, żeby nie nadpisać wcześniejszej kopii."""
    katalog.mkdir(parents=True, exist_ok=True)
    sciezka = katalog / f"{rdzen}{rozszerzenie}"
    nr = 1
    while sciezka.exists():
        sciezka = katalog / f"{rdzen}-{nr}{rozszerzenie}"
        nr += 1
    return sciezka


def unikalny_katalog(katalog: Path, nazwa: str) -> Path:
    """Nowy podkatalog w `katalog` bez kolizji z wcześniejszymi kopiami."""
    cel = unikalny_plik(katalog, nazwa)
    cel.mkdir(parents=True, exist_ok=True)
    return cel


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

    def usun(self, automat: Automat) -> None:
        self._wykonaj(self.harmonogram.usun, automat.id)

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
    katalog_danych: Path | None = None,
) -> Mapping[str, Sterownik]:
    """Sterownik dla każdego źródła; bez Harmonogramu automaty Pulsatora nie mają sterownika.

    `program` to pełna ścieżka `pulsator` do wierszy crona z nakładką.
    """
    from pulsator.sterowanie.cron import SterownikCron
    from pulsator.sterowanie.launchd import SterownikLaunchd
    from pulsator.sterowanie.systemd import SterownikSystemd
    from pulsator.sterowanie.windows import SterownikWindows

    kopia = (
        (lambda nazwa: katalog_danych / nazwa) if katalog_danych is not None else (lambda _: None)
    )
    sterowniki: dict[str, Sterownik] = {
        "cron": SterownikCron(
            polecenia, zegar, katalog_kopii=kopia("kopie-crontaba"), program=program
        ),
        "systemd": SterownikSystemd(polecenia, zegar=zegar, katalog_kopii=kopia("kopie-systemd")),
        "launchd": SterownikLaunchd(polecenia, zegar=zegar, katalog_kopii=kopia("kopie-launchd")),
        "harmonogram": SterownikWindows(
            polecenia, zegar=zegar, katalog_kopii=kopia("kopie-harmonogram")
        ),
    }
    if harmonogram is not None:
        sterowniki["pulsator"] = SterownikPulsatora(harmonogram)
    return sterowniki
