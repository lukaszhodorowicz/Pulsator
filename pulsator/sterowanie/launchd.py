"""Sterowanie LaunchAgentem: kickstart, disable/bootout, enable/bootstrap i usuwanie z kopią."""

import os
import shutil
from pathlib import Path

from pulsator.baza import domyslna_sciezka
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.sterowanie import BladSterowania, unikalny_plik, wykonaj
from pulsator.system import Polecenia
from pulsator.zegar import SystemowyZegar, Zegar
from pulsator.zrodla.launchd import PREFIKS_ID
from pulsator.zrodla.launchd_odczyt import wczytaj_plik_plist


def domyslny_katalog_kopii() -> Path:
    return domyslna_sciezka().parent / "kopie-launchd"


class SterownikLaunchd:
    def __init__(
        self,
        polecenia: Polecenia,
        katalog: Path | None = None,
        uid: int | None = None,
        zegar: Zegar | None = None,
        katalog_kopii: Path | None = None,
    ) -> None:
        self.polecenia = polecenia
        self.katalog = katalog or (Path.home() / "Library" / "LaunchAgents")
        self.uid = uid
        self.zegar: Zegar = zegar or SystemowyZegar()
        self.katalog_kopii = katalog_kopii or domyslny_katalog_kopii()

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

    def usun(self, automat: Automat) -> None:
        """Kopia plist przed zmianą, bootout i usunięcie pliku z LaunchAgents użytkownika."""
        cel = self._cel(automat)
        plik = self._plik(automat.id.removeprefix(PREFIKS_ID))
        if plik is None:
            raise BladSterowania(napisy()["usun_brak_plist"])
        baza = self.katalog.resolve()
        cel_pliku = plik.resolve()
        if cel_pliku == baza or not cel_pliku.is_relative_to(baza):
            raise BladSterowania(napisy()["usun_poza_katalogiem"], kod_http=403)
        znacznik = self.zegar.teraz().strftime("%Y%m%d-%H%M%S")
        kopia = unikalny_plik(self.katalog_kopii, f"{znacznik}-{plik.stem}", ".plist")
        shutil.copy2(plik, kopia)
        self.polecenia.uruchom(["launchctl", "bootout", cel])
        plik.unlink()
