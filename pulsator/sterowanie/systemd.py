"""Sterowanie automatem systemd użytkownika: start, stop/disable, enable/start i usuwanie."""

import json
import os
import shutil
from pathlib import Path

from pulsator.baza import domyslna_sciezka
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.sterowanie import BladSterowania, unikalny_katalog, wykonaj
from pulsator.system import Polecenia
from pulsator.zegar import SystemowyZegar, Zegar
from pulsator.zrodla.systemd import SYSTEMCTL


def domyslny_katalog_jednostek() -> Path:
    konfig = os.environ.get("XDG_CONFIG_HOME")
    baza = Path(konfig) if konfig else Path.home() / ".config"
    return baza / "systemd" / "user"


def domyslny_katalog_kopii() -> Path:
    return domyslna_sciezka().parent / "kopie-systemd"


class SterownikSystemd:
    def __init__(
        self,
        polecenia: Polecenia,
        zegar: Zegar | None = None,
        katalog_kopii: Path | None = None,
        katalog_jednostek: Path | None = None,
    ) -> None:
        self.polecenia = polecenia
        self.zegar: Zegar = zegar or SystemowyZegar()
        self.katalog_kopii = katalog_kopii or domyslny_katalog_kopii()
        self.katalog_jednostek = katalog_jednostek or domyslny_katalog_jednostek()

    @staticmethod
    def _usluga(automat: Automat) -> str:
        return automat.id.removeprefix("systemd:")

    def _cel(self, automat: Automat) -> str:
        """Timer usługi porowej (po polu activates, inaczej <usługa>.timer); usługa ciągła sama."""
        usluga = self._usluga(automat)
        if automat.rodzaj == "ciagly":
            return usluga
        wynik = self.polecenia.uruchom([*SYSTEMCTL, "list-timers", "--all", "-o", "json"])
        try:
            timery = json.loads(wynik.wyjscie) if wynik.kod == 0 else []
        except json.JSONDecodeError:
            timery = []
        for timer in timery if isinstance(timery, list) else []:
            if isinstance(timer, dict) and timer.get("activates") == usluga and timer.get("unit"):
                return str(timer["unit"])
        return usluga.removesuffix(".service") + ".timer"

    def uruchom(self, automat: Automat) -> None:
        """--no-block: usługa typu oneshot nie trzyma panelu do końca przebiegu."""
        wykonaj(self.polecenia, [*SYSTEMCTL, "start", "--no-block", self._usluga(automat)])

    def wstrzymaj(self, automat: Automat) -> None:
        cel = self._cel(automat)
        wykonaj(self.polecenia, [*SYSTEMCTL, "stop", cel])
        wykonaj(self.polecenia, [*SYSTEMCTL, "disable", cel])

    def wznow(self, automat: Automat) -> None:
        cel = self._cel(automat)
        wykonaj(self.polecenia, [*SYSTEMCTL, "enable", cel])
        wykonaj(self.polecenia, [*SYSTEMCTL, "start", cel])

    def _fragment_path(self, jednostka: str) -> str:
        wynik = self.polecenia.uruchom([*SYSTEMCTL, "show", "-p", "FragmentPath", jednostka])
        if wynik.kod != 0:
            return ""
        for linia in wynik.wyjscie.splitlines():
            klucz, _, wartosc = linia.partition("=")
            if klucz == "FragmentPath":
                return wartosc.strip()
        return ""

    def _sprawdz_sciezke_uzytkownika(self, sciezka: Path) -> None:
        baza = self.katalog_jednostek.resolve()
        cel = sciezka.resolve()
        if cel == baza or not cel.is_relative_to(baza):
            raise BladSterowania(napisy()["usun_poza_katalogiem"], kod_http=403)

    def _pliki_jednostek(self, jednostki: list[str]) -> list[Path]:
        pliki: list[Path] = []
        for jednostka in jednostki:
            if not jednostka or "/" in jednostka or "\\" in jednostka or ".." in jednostka:
                raise BladSterowania(napisy()["usun_poza_katalogiem"], kod_http=403)
            fragment = self._fragment_path(jednostka)
            if fragment:
                sciezka = Path(fragment)
                self._sprawdz_sciezke_uzytkownika(sciezka)
                if sciezka.exists() or sciezka.is_symlink():
                    pliki.append(sciezka)
                continue
            kandydat = self.katalog_jednostek / jednostka
            if kandydat.exists() or kandydat.is_symlink():
                self._sprawdz_sciezke_uzytkownika(kandydat)
                pliki.append(kandydat)
        return pliki

    def usun(self, automat: Automat) -> None:
        """Kopia plików w danych Pulsatora, stop i disable jednostek, usunięcie, daemon-reload."""
        usluga = self._usluga(automat)
        jednostki = [usluga] if automat.rodzaj == "ciagly" else [self._cel(automat), usluga]
        pliki = self._pliki_jednostek(jednostki)
        if not pliki:
            raise BladSterowania(napisy()["usun_brak_plikow_systemd"])
        znacznik = self.zegar.teraz().strftime("%Y%m%d-%H%M%S")
        cel_kopii = unikalny_katalog(self.katalog_kopii, f"{znacznik}-{usluga}")
        for plik in pliki:
            shutil.copy2(plik, cel_kopii / plik.name)
        for jednostka in jednostki:
            wykonaj(self.polecenia, [*SYSTEMCTL, "stop", jednostka])
            wykonaj(self.polecenia, [*SYSTEMCTL, "disable", jednostka])
        for plik in pliki:
            plik.unlink()
        wykonaj(self.polecenia, [*SYSTEMCTL, "daemon-reload"])
