"""Instalacja Pulsatora jako usługi startującej z maszyną: wspólny kontekst i wybór systemu."""

import getpass
import os
import platform
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pulsator.baza import Baza, domyslna_sciezka
from pulsator.haslo import ma_haslo, zapisz_haslo
from pulsator.system import Polecenia, WynikPolecenia

DOMYSLNY_HOST = "0.0.0.0"
DOMYSLNY_PORT = 8765
PRZEKAZYWANE_ZMIENNE = ("PATH", "XDG_DATA_HOME")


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

    def polecenie_panelu(self) -> list[str]:
        return [*self.program, "panel", "--host", self.host, "--port", str(self.port)]


class Instalator(Protocol):
    """Moduł jednego systemu (linux, macos, windows) z tymi dwiema funkcjami."""

    def zainstaluj(self, kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> str: ...
    def odinstaluj(self, kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None: ...


def kontekst_systemu(host: str = DOMYSLNY_HOST, port: int = DOMYSLNY_PORT) -> Kontekst:
    """Kontekst tego komputera; panel startuje tym samym Pythonem, który ma pakiet."""
    srodowisko = {k: os.environ[k] for k in PRZEKAZYWANE_ZMIENNE if os.environ.get(k)}
    uzytkownik = getpass.getuser()
    if platform.system() == "Windows" and os.environ.get("USERDOMAIN"):
        uzytkownik = f"{os.environ['USERDOMAIN']}\\{uzytkownik}"
    return Kontekst(
        system=platform.system(),
        dom=Path.home(),
        uzytkownik=uzytkownik,
        program=[sys.executable, "-m", "pulsator"],
        dane=domyslna_sciezka().parent,
        srodowisko=srodowisko,
        uid=os.getuid() if hasattr(os, "getuid") else None,
        host=host,
        port=port,
    )


def wymagaj(polecenia: Polecenia, polecenie: list[str], rada: str = "") -> WynikPolecenia:
    """Uruchamia polecenie; kod różny od zera kończy instalację czytelnym błędem."""
    wynik = polecenia.uruchom(polecenie)
    if wynik.kod != 0:
        opis = (wynik.blad or wynik.wyjscie).strip() or f"kod {wynik.kod}"
        tresc = f"Polecenie {' '.join(polecenie)} nie powiodło się: {opis}"
        raise BladInstalacji(f"{tresc}\n{rada}" if rada else tresc)
    return wynik


def pytaj_o_haslo(pytaj: Callable[[str], str] = getpass.getpass, proby: int = 3) -> str:
    """Pyta dwa razy o nowe hasło panelu; puste albo niezgodne każe spróbować jeszcze raz."""
    for _ in range(proby):
        haslo = pytaj("Nowe hasło panelu: ")
        if not haslo:
            print("Hasło nie może być puste.", file=sys.stderr)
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
) -> str:
    """Ustawia hasło, gdy go nie ma, i zakłada usługę panelu; zwraca, gdzie ją założono."""
    if not ma_haslo(baza):
        zapisz_haslo(baza, pytaj_o_haslo(pytaj))
    return _instalator(kontekst).zainstaluj(kontekst, polecenia, baza)


def odinstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None:
    """Usuwa usługę panelu i autostart; baza z danymi i hasłem zostaje."""
    _instalator(kontekst).odinstaluj(kontekst, polecenia, baza)


def _instalator(kontekst: Kontekst) -> Instalator:
    from pulsator.instalacja import linux, macos, windows

    instalatory: dict[str, Instalator] = {"Linux": linux, "Darwin": macos, "Windows": windows}
    if kontekst.system not in instalatory:
        raise BladInstalacji(f"System {kontekst.system} nie jest obsługiwany.")
    return instalatory[kontekst.system]
