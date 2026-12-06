"""Jedyna droga Pulsatora do systemu: interfejs Polecenia, prawdziwa i udawana wersja."""

import subprocess
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class WynikPolecenia:
    kod: int
    wyjscie: str
    blad: str


class Polecenia(Protocol):
    def uruchom(self, polecenie: list[str]) -> WynikPolecenia: ...


class SystemowePolecenia:
    def uruchom(self, polecenie: list[str]) -> WynikPolecenia:
        try:
            p = subprocess.run(polecenie, capture_output=True, text=True, check=False)
        except FileNotFoundError as e:
            return WynikPolecenia(127, "", str(e))
        return WynikPolecenia(p.returncode, p.stdout, p.stderr)


@dataclass
class UdawanePolecenia:
    """Zwraca przygotowane wyniki i zapisuje wywołania; nieznane polecenie daje kod 127."""

    wyniki: dict[tuple[str, ...], WynikPolecenia] = field(default_factory=dict)
    wywolania: list[list[str]] = field(default_factory=list)

    def uruchom(self, polecenie: list[str]) -> WynikPolecenia:
        self.wywolania.append(list(polecenie))
        return self.wyniki.get(tuple(polecenie), WynikPolecenia(127, "", "nieznane polecenie"))
