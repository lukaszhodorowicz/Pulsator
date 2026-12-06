"""Sterowanie LaunchAgentem: launchctl kickstart, disable z wyładowaniem, enable z załadowaniem."""

import os
from pathlib import Path

from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.sterowanie import BladSterowania, wykonaj
from pulsator.system import Polecenia
from pulsator.zrodla.launchd import PREFIKS_ID
from pulsator.zrodla.launchd_odczyt import wczytaj_plik_plist


class SterownikLaunchd:
    def __init__(
        self, polecenia: Polecenia, katalog: Path | None = None, uid: int | None = None
    ) -> None:
        self.polecenia = polecenia
        self.katalog = katalog or (Path.home() / "Library" / "LaunchAgents")
        self.uid = uid

    def _domena(self) -> str:
        uid = self.uid if self.uid is not None else getattr(os, "getuid", lambda: None)()
        if not isinstance(uid, int):
            raise BladSterowania(napisy()["sterowanie_brak_uid"])
        return f"gui/{uid}"

    def _cel(self, automat: Automat) -> str:
        return f"{self._domena()}/{automat.id.removeprefix(PREFIKS_ID)}"

    def _plik(self, etykieta: str) -> Path | None:
        if not self.katalog.is_dir():
            return None
        for sciezka in sorted(self.katalog.glob("*.plist")):
            wpis = wczytaj_plik_plist(sciezka)
            if wpis is not None and wpis.etykieta == etykieta:
                return sciezka
        return None

    def uruchom(self, automat: Automat) -> None:
        wykonaj(self.polecenia, ["launchctl", "kickstart", self._cel(automat)])

    def wstrzymaj(self, automat: Automat) -> None:
        """Samo disable nie zdejmuje załadowanego zadania, więc bootout; błąd = już wyładowany."""
        cel = self._cel(automat)
        wykonaj(self.polecenia, ["launchctl", "disable", cel])
        self.polecenia.uruchom(["launchctl", "bootout", cel])

    def wznow(self, automat: Automat) -> None:
        """Enable i załadowanie pliku z powrotem; błąd bootstrap = zadanie już załadowane."""
        wykonaj(self.polecenia, ["launchctl", "enable", self._cel(automat)])
        plik = self._plik(automat.id.removeprefix(PREFIKS_ID))
        if plik is not None:
            self.polecenia.uruchom(["launchctl", "bootstrap", self._domena(), str(plik)])
