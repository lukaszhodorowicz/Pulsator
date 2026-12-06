"""Źródło automatów z systemd użytkownika: timery, usługi ciągłe i historia z dziennika."""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from pulsator.model import Automat, Przebieg, StanUslugi
from pulsator.system import Polecenia
from pulsator.zrodla.dziennik_systemd import przebiegi_z_dziennika

SYSTEMCTL = ["systemctl", "--user"]
POLA_SHOW = "Description,FragmentPath,ExecStart,ActiveState,ActiveEnterTimestamp,NRestarts"
KATALOGI_SYSTEMU = ("/usr/", "/lib/")
_ARGV = re.compile(r"argv\[\]=(.*?) ;")
NAZWA_OD, NAZWA_DO = 3, 60


def krotka_nazwa(opis: str, usluga: str) -> str:
    """Opis jednostki do pierwszego »(« i »:« bez kropki na końcu; poza 3..60 znaków jednostka."""
    nazwa = opis.split("(", 1)[0].split(":", 1)[0].strip().rstrip(" .")
    if NAZWA_OD <= len(nazwa) <= NAZWA_DO:
        return nazwa
    return usluga.removesuffix(".service")


def _chwila_usec(wartosc: Any) -> datetime | None:
    if isinstance(wartosc, int | float) and wartosc > 0:
        return datetime.fromtimestamp(wartosc / 1_000_000, UTC)
    return None


def _chwila_unix(wartosc: str) -> datetime | None:
    """ActiveEnterTimestamp z `--timestamp=unix` ma postać @<sekundy>."""
    try:
        sekundy = int(wartosc.lstrip("@"))
    except ValueError:
        return None
    return datetime.fromtimestamp(sekundy, UTC) if sekundy > 0 else None


def _wlasciwosci(wyjscie: str) -> dict[str, str]:
    wynik: dict[str, str] = {}
    for linia in wyjscie.splitlines():
        klucz, _, wartosc = linia.partition("=")
        if klucz:
            wynik[klucz] = wartosc
    return wynik


def _polecenie(exec_start: str) -> str:
    m = _ARGV.search(exec_start)
    return m.group(1) if m else exec_start


def _z_systemu(sciezka: str) -> bool:
    """Jednostka z pakietu (S10) albo bez pliku: nie należy do właściciela komputera."""
    return not sciezka or sciezka.startswith(KATALOGI_SYSTEMU)


@dataclass
class ZrodloSystemd:
    polecenia: Polecenia
    maszyna: str
    _nastepne: dict[str, datetime | None] = field(default_factory=dict)
    _jednostki: dict[str, str] = field(default_factory=dict)

    def _json(self, polecenie: list[str]) -> list[dict[str, Any]]:
        wynik = self.polecenia.uruchom(polecenie)
        if wynik.kod != 0:
            return []
        try:
            dane = json.loads(wynik.wyjscie or "[]")
        except json.JSONDecodeError:
            return []
        return [d for d in dane if isinstance(d, dict)] if isinstance(dane, list) else []

    def _pokaz(self, jednostka: str) -> dict[str, str]:
        wynik = self.polecenia.uruchom(
            [*SYSTEMCTL, "show", "--timestamp=unix", "-p", POLA_SHOW, jednostka]
        )
        return _wlasciwosci(wynik.wyjscie) if wynik.kod == 0 else {}

    def _timery(self) -> list[dict[str, Any]]:
        return self._json([*SYSTEMCTL, "list-timers", "--all", "-o", "json"])

    def _automat(
        self, usluga: str, wl: dict[str, str], rodzaj: Literal["porowy", "ciagly"]
    ) -> Automat:
        automat_id = f"systemd:{usluga}"
        self._jednostki[automat_id] = usluga
        opis = wl.get("Description", "")
        return Automat(
            id=automat_id,
            maszyna=self.maszyna,
            zrodlo="systemd",
            nazwa=krotka_nazwa(opis, usluga),
            polecenie=_polecenie(wl.get("ExecStart", "")),
            rodzaj=rodzaj,
            opis=opis,
        )

    def automaty(self) -> list[Automat]:
        wynik: list[Automat] = []
        uslugi_timerow: set[str] = set()
        for timer in self._timery():
            nazwa, usluga = str(timer.get("unit", "")), str(timer.get("activates", ""))
            if not nazwa or not usluga:
                continue
            uslugi_timerow.add(usluga)
            if _z_systemu(self._pokaz(nazwa).get("FragmentPath", "")):
                continue
            wl = self._pokaz(usluga)
            if _z_systemu(wl.get("FragmentPath", "")):
                continue
            wynik.append(self._automat(usluga, wl, "porowy"))
            self._nastepne[f"systemd:{usluga}"] = _chwila_usec(timer.get("next"))
        pliki = [*SYSTEMCTL, "list-unit-files", "--type=service", "--state=enabled", "-o", "json"]
        for plik in self._json(pliki):
            usluga = str(plik.get("unit_file", ""))
            if not usluga or "@" in usluga or usluga in uslugi_timerow:
                continue
            wl = self._pokaz(usluga)
            if _z_systemu(wl.get("FragmentPath", "")):
                continue
            wynik.append(self._automat(usluga, wl, "ciagly"))
        return wynik

    def _jednostka(self, automat: Automat) -> str:
        return self._jednostki.get(automat.id, automat.id.removeprefix("systemd:"))

    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]:
        jednostka = self._jednostka(automat)
        polecenie = ["journalctl", "--user", "-u", jednostka, "-o", "json"]
        wynik = self.polecenia.uruchom([*polecenie, "--since", f"@{int(od.timestamp())}"])
        if wynik.kod != 0:
            return []
        return przebiegi_z_dziennika(wynik.wyjscie, automat.id, jednostka, od)

    def nastepny(self, automat: Automat) -> datetime | None:
        if automat.rodzaj == "ciagly":
            return None
        if automat.id not in self._nastepne:
            for timer in self._timery():
                usluga = f"systemd:{timer.get('activates', '')}"
                self._nastepne[usluga] = _chwila_usec(timer.get("next"))
        return self._nastepne.get(automat.id)

    def terminy(self, automat: Automat, od: datetime, do: datetime) -> list[datetime]:
        """Timer zna tylko najbliższy termin."""
        n = self.nastepny(automat)
        return [n] if n is not None and od <= n < do else []

    def stan_uslugi(self, automat: Automat) -> StanUslugi | None:
        """Stan usługi ciągłej z ActiveState, ActiveEnterTimestamp i NRestarts (S13, S14)."""
        wl = self._pokaz(self._jednostka(automat))
        if not wl:
            return None
        chodzi = wl.get("ActiveState") in ("active", "reloading")
        restarty = wl.get("NRestarts", "0")
        return StanUslugi(
            stan="chodzi" if chodzi else "stoi",
            od=_chwila_unix(wl.get("ActiveEnterTimestamp", "")) if chodzi else None,
            restarty=int(restarty) if restarty.isdigit() else 0,
        )

    def dostepne(self) -> bool:
        return self.polecenia.uruchom([*SYSTEMCTL, "list-timers", "--all", "-o", "json"]).kod == 0
