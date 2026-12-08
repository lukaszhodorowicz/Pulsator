"""Instalacja Pulsatora jako usługi startującej z maszyną: wspólny kontekst i wybór systemu."""

import getpass
import os
import platform
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pulsator.baza import Baza, domyslna_sciezka
from pulsator.dostep import (
    DOMYSLNY_HOST,
    DOMYSLNY_PORT,
    MIN_DLUGOSC_HASLA,
    ma_haslo,
    sciezka_ustawien,
    ustaw_haslo,
)
from pulsator.system import Polecenia, WynikPolecenia

PRZEKAZYWANE_ZMIENNE = ("PATH", "XDG_DATA_HOME")
KATALOGI_SESJI = Path("/run/user")
# Proces usługi (systemd, launchd, Harmonogram Windows) pomija PULSATOR_LANG ze swojego środowiska,
# więc o języku decyduje plik w katalogu danych, który zapisuje instalacja i przełącznik w panelu.
FLAGA_JEZYKA_Z_DANYCH = "--jezyk-z-danych"
Czekaj = Callable[[float], None]


class BladInstalacji(Exception):
    """Polecenie systemu odmówiło; treść mówi, co się nie udało i co zrobić."""


@dataclass(frozen=True)
class Kontekst:
    """Wszystko, co instalacja wie o komputerze; w testach podawane wprost."""

    system: str
    dom: Path
    uzytkownik: str
    program: list[str]
    dane: Path
    srodowisko: dict[str, str] = field(default_factory=dict)
    uid: int | None = None
    host: str = DOMYSLNY_HOST
    port: int = DOMYSLNY_PORT
    maszyna: str = ""
    katalog_sesji: Path | None = None
    tylko_zbieracz: bool = False

    def polecenie_panelu(self) -> list[str]:
        return [*self.program, "panel", "--host", self.host, "--port", str(self.port)]

    def polecenie_uslugi(self) -> list[str]:
        polecenie = (
            ["zbieraj"] if self.tylko_zbieracz else self.polecenie_panelu()[len(self.program) :]
        )
        return [*self.program, FLAGA_JEZYKA_Z_DANYCH, *polecenie]


class Instalator(Protocol):
    """Moduł jednego systemu (linux, macos, windows) z tymi dwiema funkcjami."""

    def zainstaluj(
        self, kontekst: Kontekst, polecenia: Polecenia, baza: Baza, czekaj: Czekaj
    ) -> str: ...
    def odinstaluj(self, kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None: ...


def katalog_sesji(
    srodowisko: Mapping[str, str], uid: int | None, katalogi: Path = KATALOGI_SESJI
) -> Path | None:
    """Katalog menedżera użytkownika, gdy sesja (np. SSH) nie ma XDG_RUNTIME_DIR; inaczej None."""
    if uid is None or srodowisko.get("XDG_RUNTIME_DIR"):
        return None
    return katalogi / str(uid)


def kontekst_systemu(
    host: str = DOMYSLNY_HOST, port: int = DOMYSLNY_PORT, tylko_zbieracz: bool = False
) -> Kontekst:
    """Kontekst tego komputera; usługa startuje tym samym Pythonem, który ma pakiet."""
    srodowisko = {k: os.environ[k] for k in PRZEKAZYWANE_ZMIENNE if os.environ.get(k)}
    uzytkownik = getpass.getuser()
    if platform.system() == "Windows" and os.environ.get("USERDOMAIN"):
        uzytkownik = f"{os.environ['USERDOMAIN']}\\{uzytkownik}"
    uid = os.getuid() if hasattr(os, "getuid") else None
    return Kontekst(
        system=platform.system(),
        dom=Path.home(),
        uzytkownik=uzytkownik,
        program=[sys.executable, "-m", "pulsator"],
        dane=domyslna_sciezka().parent,
        srodowisko=srodowisko,
        uid=uid,
        host=host,
        port=port,
        maszyna=platform.machine(),
        katalog_sesji=katalog_sesji(os.environ, uid),
        tylko_zbieracz=tylko_zbieracz,
    )


def blad_polecenia(polecenie: list[str], wynik: WynikPolecenia, rada: str = "") -> BladInstalacji:
    """Błąd instalacji z opisem nieudanego polecenia i radą, co zrobić."""
    opis = (wynik.blad or wynik.wyjscie).strip() or f"kod {wynik.kod}"
    tresc = f"Polecenie {' '.join(polecenie)} nie powiodło się: {opis}"
    return BladInstalacji(f"{tresc}\n{rada}" if rada else tresc)


def wymagaj(polecenia: Polecenia, polecenie: list[str], rada: str = "") -> WynikPolecenia:
    """Uruchamia polecenie; kod różny od zera kończy instalację czytelnym błędem."""
    wynik = polecenia.uruchom(polecenie)
    if wynik.kod != 0:
        raise blad_polecenia(polecenie, wynik, rada)
    return wynik


def pytaj_o_haslo(pytaj: Callable[[str], str] = getpass.getpass, proby: int = 3) -> str:
    """Pyta dwa razy o nowe hasło panelu; za krótkie albo niezgodne każe spróbować jeszcze raz."""
    for _ in range(proby):
        haslo = pytaj("Nowe hasło panelu: ")
        if not haslo:
            print("Hasło nie może być puste.", file=sys.stderr)
            continue
        if len(haslo) < MIN_DLUGOSC_HASLA:
            print(f"Hasło musi mieć co najmniej {MIN_DLUGOSC_HASLA} znaków.", file=sys.stderr)
            continue
        if pytaj("Powtórz hasło: ") == haslo:
            return haslo
        print("Hasła się różnią.", file=sys.stderr)
    raise BladInstalacji("Nie ustawiono hasła panelu; instalacja przerwana.")


def zainstaluj(
    kontekst: Kontekst,
    polecenia: Polecenia,
    baza: Baza,
    pytaj: Callable[[str], str] = getpass.getpass,
    czekaj: Czekaj = time.sleep,
) -> str:
    """Ustawia hasło panelu (gdy to nie sam zbieracz i hasła nie ma) i zakłada usługę.

    `czekaj` to przerwa między odpytaniami systemu (Mac czeka, aż stara usługa się zamknie).
    """
    if not kontekst.tylko_zbieracz:
        plik_ustawien = sciezka_ustawien(kontekst.dane)
        if not ma_haslo(plik_ustawien):
            ustaw_haslo(pytaj_o_haslo(pytaj), plik_ustawien)
    return _instalator(kontekst).zainstaluj(kontekst, polecenia, baza, czekaj)


def odinstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None:
    """Usuwa usługę panelu i autostart; katalog z bazą i hasłem zostaje."""
    _instalator(kontekst).odinstaluj(kontekst, polecenia, baza)


def _instalator(kontekst: Kontekst) -> Instalator:
    from pulsator.instalacja import linux, macos, windows

    instalatory: dict[str, Instalator] = {"Linux": linux, "Darwin": macos, "Windows": windows}
    if kontekst.system not in instalatory:
        raise BladInstalacji(f"System {kontekst.system} nie jest obsługiwany.")
    return instalatory[kontekst.system]
