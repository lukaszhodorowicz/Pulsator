"""Harmonogram oparty o LaunchAgents użytkownika i polecenie launchctl na macOS."""

import os
import platform
import plistlib
from pathlib import Path
from typing import Any

from pulsator.harmonogram.pora import (
    BladHarmonogramu,
    Pora,
    klucz_wpisu_automatu,
    sprawdz_automat_pulsatora,
)
from pulsator.model import Automat
from pulsator.system import Polecenia, SystemowePolecenia

PREFIKS_ETYKIETY = "pl.pulsator."


def _domyslny_uid() -> int | None:
    pobierz = getattr(os, "getuid", None)
    wynik = pobierz() if callable(pobierz) else None
    return wynik if isinstance(wynik, int) else None


def _wczytaj_plist(sciezka: Path) -> dict[str, Any]:
    try:
        dane = plistlib.loads(sciezka.read_bytes())
    except (OSError, plistlib.InvalidFileException, ValueError) as blad:
        raise BladHarmonogramu(f"nie można odczytać pliku plist {sciezka}: {blad}") from blad
    if not isinstance(dane, dict):
        raise BladHarmonogramu(f"nieprawidłowa zawartość pliku plist: {sciezka}")
    return dane


def _zapisz_plist(sciezka: Path, dane: dict[str, Any]) -> None:
    sciezka.parent.mkdir(parents=True, exist_ok=True)
    zawartosc = plistlib.dumps(dane, fmt=plistlib.FMT_XML)
    tymczasowy = sciezka.with_suffix(".plist.tmp")
    tymczasowy.write_bytes(zawartosc)
    tymczasowy.replace(sciezka)


class HarmonogramLaunchd:
    """Zapisuje automaty Pulsatora jako ~/Library/LaunchAgents/pl.pulsator.<id>.plist."""

    def __init__(
        self,
        katalog: Path | None = None,
        polecenia: Polecenia | None = None,
        uid: int | None = None,
        system: str | None = None,
        polecenie_pulsatora: str = "pulsator",
    ) -> None:
        self._katalog = katalog or (Path.home() / "Library" / "LaunchAgents")
        self._polecenia: Polecenia = polecenia or SystemowePolecenia()
        self._uid = uid
        self._system = system if system is not None else platform.system()
        self._polecenie_pulsatora = polecenie_pulsatora

    def etykieta(self, automat_id: str) -> str:
        return f"{PREFIKS_ETYKIETY}{klucz_wpisu_automatu(automat_id)}"

    def sciezka_plist(self, automat_id: str) -> Path:
        return self._katalog / f"{self.etykieta(automat_id)}.plist"

    def _uid_uzytkownika(self) -> int:
        uid = self._uid if self._uid is not None else _domyslny_uid()
        if uid is None:
            raise BladHarmonogramu("nie można ustalić identyfikatora użytkownika (uid)")
        self._uid = uid
        return uid

    def _domena(self) -> str:
        return f"gui/{self._uid_uzytkownika()}"

    def _cel(self, automat_id: str) -> str:
        return f"{self._domena()}/{self.etykieta(automat_id)}"

    def dostepne(self) -> bool:
        if self._system != "Darwin":
            return False
        uid = self._uid if self._uid is not None else _domyslny_uid()
        if uid is None:
            return False
        return self._polecenia.uruchom(["launchctl", "print", f"gui/{uid}"]).kod == 0

    def zapisz(self, automat: Automat, pora: Pora | None = None) -> None:
        sprawdz_automat_pulsatora(automat)
        pora_wpisu = pora if pora is not None else Pora.z_opisu(automat.harmonogram_slowami)
        sciezka = self.sciezka_plist(automat.id)
        istnial = sciezka.exists()
        poprzednie = sciezka.read_bytes() if istnial else None
        dane: dict[str, Any] = {
            "Label": self.etykieta(automat.id),
            "ProgramArguments": [self._polecenie_pulsatora, "uruchom", automat.id],
            **pora_wpisu.na_launchd(),
        }
        if automat.wstrzymany:
            dane["Disabled"] = True
        if istnial:
            self._polecenia.uruchom(["launchctl", "bootout", self._cel(automat.id)])
        _zapisz_plist(sciezka, dane)
        if not automat.wstrzymany:
            wynik = self._polecenia.uruchom(
                ["launchctl", "bootstrap", self._domena(), str(sciezka)]
            )
            if wynik.kod != 0:
                if poprzednie is None:
                    sciezka.unlink(missing_ok=True)
                else:
                    sciezka.write_bytes(poprzednie)
                raise BladHarmonogramu(wynik.blad or f"launchctl bootstrap zwrócił kod {wynik.kod}")

    def usun(self, automat_id: str) -> None:
        sciezka = self.sciezka_plist(automat_id)
        self._polecenia.uruchom(["launchctl", "bootout", self._cel(automat_id)])
        sciezka.unlink(missing_ok=True)

    def wstrzymaj(self, automat_id: str) -> None:
        sciezka = self.sciezka_plist(automat_id)
        if not sciezka.exists():
            raise BladHarmonogramu(f"brak pliku plist: {sciezka}")
        dane = _wczytaj_plist(sciezka)
        if dane.get("Disabled") is True:
            return
        wynik = self._polecenia.uruchom(["launchctl", "bootout", self._cel(automat_id)])
        if wynik.kod != 0:
            raise BladHarmonogramu(wynik.blad or f"launchctl bootout zwrócił kod {wynik.kod}")
        dane["Disabled"] = True
        _zapisz_plist(sciezka, dane)

    def wznow(self, automat_id: str) -> None:
        sciezka = self.sciezka_plist(automat_id)
        if not sciezka.exists():
            raise BladHarmonogramu(f"brak pliku plist: {sciezka}")
        poprzednie = sciezka.read_bytes()
        dane = _wczytaj_plist(sciezka)
        if not dane.get("Disabled"):
            return
        dane.pop("Disabled", None)
        _zapisz_plist(sciezka, dane)
        wynik = self._polecenia.uruchom(["launchctl", "bootstrap", self._domena(), str(sciezka)])
        if wynik.kod != 0:
            sciezka.write_bytes(poprzednie)
            raise BladHarmonogramu(wynik.blad or f"launchctl bootstrap zwrócił kod {wynik.kod}")

    def uruchom_teraz(self, automat_id: str) -> None:
        wynik = self._polecenia.uruchom(["launchctl", "kickstart", self._cel(automat_id)])
        if wynik.kod != 0:
            raise BladHarmonogramu(wynik.blad or f"launchctl kickstart zwrócił kod {wynik.kod}")
