"""Jedyna droga Pulsatora do systemu: interfejs Polecenia, prawdziwa i udawana wersja."""

import locale
import os
import signal
import subprocess
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class WynikPolecenia:
    kod: int
    wyjscie: str
    blad: str
    przekroczony_czas: bool = False


class Polecenia(Protocol):
    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        """Uruchamia polecenie; `kodowanie` (np. "oem" dla konsoli Windows) dekoduje wydruk.

        Po `limit_s` sekundach proces z dziećmi jest zabijany, a wynik ma `przekroczony_czas`.
        `wejscie` trafia na standardowe wejście polecenia (np. nowy crontab dla `crontab -`).
        """
        ...


class SystemowePolecenia:
    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        dane_wejscia = _bajty(wejscie, kodowanie) if wejscie is not None else None
        try:
            p = subprocess.Popen(
                polecenie,
                stdin=subprocess.PIPE if dane_wejscia is not None else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=os.name != "nt",
            )
        except FileNotFoundError as e:
            return WynikPolecenia(127, "", str(e))
        przekroczony = False
        try:
            wyjscie, blad = p.communicate(input=dane_wejscia, timeout=limit_s)
        except subprocess.TimeoutExpired:
            przekroczony = True
            _zabij(p)
            wyjscie, blad = p.communicate()
        return WynikPolecenia(
            p.returncode, _tekst(wyjscie, kodowanie), _tekst(blad, kodowanie), przekroczony
        )


def _bajty(tekst: str, kodowanie: str | None) -> bytes:
    """Tekst na bajty dla stdin polecenia."""
    if kodowanie is None:
        kodowanie = locale.getpreferredencoding(False)
    try:
        return tekst.encode(kodowanie, errors="replace")
    except LookupError:
        return tekst.encode(errors="replace")


def _zabij(p: "subprocess.Popen[bytes]") -> None:
    """Zabija proces razem z procesami potomnymi, które trzymają wydruk."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        p.kill()
        return
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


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
    limity: list[float | None] = field(default_factory=list)
    wejscia: list[str | None] = field(default_factory=list)

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        self.wywolania.append(list(polecenie))
        self.limity.append(limit_s)
        self.wejscia.append(wejscie)
        return self.wyniki.get(tuple(polecenie), WynikPolecenia(127, "", "nieznane polecenie"))
