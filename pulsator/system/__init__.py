"""Jedyna droga Pulsatora do systemu: interfejs Polecenia, prawdziwa i udawana wersja."""

import locale
import subprocess
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class WynikPolecenia:
    kod: int
    wyjscie: str
    blad: str


class Polecenia(Protocol):
    def uruchom(self, polecenie: list[str], kodowanie: str | None = None) -> WynikPolecenia:
        """Uruchamia polecenie; `kodowanie` (np. "oem" dla konsoli Windows) dekoduje wydruk."""
        ...


class SystemowePolecenia:
    def uruchom(self, polecenie: list[str], kodowanie: str | None = None) -> WynikPolecenia:
        try:
            p = subprocess.run(polecenie, capture_output=True, check=False)
        except FileNotFoundError as e:
            return WynikPolecenia(127, "", str(e))
        return WynikPolecenia(
            p.returncode, _tekst(p.stdout, kodowanie), _tekst(p.stderr, kodowanie)
        )


def _tekst(dane: bytes, kodowanie: str | None) -> str:
    """Bajty wydruku jako tekst: podane kodowanie albo domyślne kodowanie systemu."""
    if kodowanie is None:
        kodowanie = locale.getpreferredencoding(False)
    try:
        return dane.decode(kodowanie, errors="replace")
    except LookupError:
        return dane.decode(errors="replace")


@dataclass
class UdawanePolecenia:
    """Zwraca przygotowane wyniki i zapisuje wywołania; nieznane polecenie daje kod 127."""

    wyniki: dict[tuple[str, ...], WynikPolecenia] = field(default_factory=dict)
    wywolania: list[list[str]] = field(default_factory=list)

    def uruchom(self, polecenie: list[str], kodowanie: str | None = None) -> WynikPolecenia:
        self.wywolania.append(list(polecenie))
        return self.wyniki.get(tuple(polecenie), WynikPolecenia(127, "", "nieznane polecenie"))
