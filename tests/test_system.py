"""Testy warstwy dostępu do systemu."""

import os
import subprocess

from pytest import MonkeyPatch

from pulsator.system import SystemowePolecenia, UdawanePolecenia, WynikPolecenia


class UdawanyProces:
    """Zastępuje subprocess.Popen: zwraca przygotowany wydruk albo przekracza czas."""

    pid = 4321

    def __init__(self, wyjscie: bytes, przekroczy: bool = False) -> None:
        self.wyjscie = wyjscie
        self.przekroczy = przekroczy
        self.returncode = 0
        self.limity: list[float | None] = []
        self.wejscia: list[bytes | None] = []

    def communicate(
        self, input: bytes | None = None, timeout: float | None = None
    ) -> tuple[bytes, bytes]:
        self.limity.append(timeout)
        self.wejscia.append(input)
        if self.przekroczy and timeout is not None:
            raise subprocess.TimeoutExpired("x", timeout)
        if self.przekroczy:
            self.returncode = -9
        return self.wyjscie, b""


def test_udawane_polecenia_zwracaja_przygotowany_wynik() -> None:
    p = UdawanePolecenia({("crontab", "-l"): WynikPolecenia(0, "* * * * * x\n", "")})
    assert p.uruchom(["crontab", "-l"]).wyjscie == "* * * * * x\n"
    assert p.wywolania == [["crontab", "-l"]]


def test_nieznane_polecenie_zwraca_blad() -> None:
    assert UdawanePolecenia().uruchom(["systemctl"]).kod == 127


def test_systemowe_polecenia_dekoduja_strone_kodowa_konsoli(monkeypatch: MonkeyPatch) -> None:
    """Wydruk schtasks w stronie kodowej konsoli (cp852) dekodowany bez krzaków."""

    monkeypatch.setattr(
        subprocess, "Popen", lambda *_a, **_k: UdawanyProces("Żaneta zażółć".encode("cp852"))
    )
    wynik = SystemowePolecenia().uruchom(["schtasks"], kodowanie="cp852")
    assert wynik.wyjscie == "Żaneta zażółć"
    assert SystemowePolecenia().uruchom(["x"], kodowanie="brak-takiego").kod == 0


def test_polecenia_przekazuja_wejscie_na_stdin(monkeypatch: MonkeyPatch) -> None:
    """`wejscie` trafia na stdin polecenia (np. `crontab -`), a UdawanePolecenia je zapisują."""
    proces = UdawanyProces(b"")
    otwarcia: list[dict[str, object]] = []

    def udawany_popen(*_a: object, **k: object) -> UdawanyProces:
        otwarcia.append(k)
        return proces

    monkeypatch.setattr(subprocess, "Popen", udawany_popen)
    wynik = SystemowePolecenia().uruchom(["crontab", "-"], wejscie="0 7 * * * x\n")
    assert wynik.kod == 0
    assert proces.wejscia == [b"0 7 * * * x\n"]
    assert otwarcia[0]["stdin"] == subprocess.PIPE

    udawane = UdawanePolecenia({("crontab", "-"): WynikPolecenia(0, "", "")})
    assert udawane.uruchom(["crontab", "-"], wejscie="0 7 * * * x\n").kod == 0
    assert udawane.wejscia == ["0 7 * * * x\n"]


def test_systemowe_polecenia_zabijaja_proces_po_limicie(monkeypatch: MonkeyPatch) -> None:
    """Po limicie czasu cała grupa procesów dostaje SIGKILL, a wynik ma przekroczony czas."""
    proces = UdawanyProces(b"czesciowy wydruk\n", przekroczy=True)
    zabite: list[tuple[int, int]] = []
    monkeypatch.setattr(subprocess, "Popen", lambda *_a, **_k: proces)
    monkeypatch.setattr(os, "name", "posix")
    monkeypatch.setattr(os, "killpg", lambda pid, sygnal: zabite.append((pid, sygnal)))
    wynik = SystemowePolecenia().uruchom(["dlugie"], limit_s=5.0)
    assert wynik.przekroczony_czas
    assert wynik.wyjscie == "czesciowy wydruk\n"
    assert zabite and zabite[0][0] == 4321
    assert proces.limity == [5.0, None]


def test_systemowe_polecenia_brak_programu(monkeypatch: MonkeyPatch) -> None:
    def brak(*_a: object, **_k: object) -> None:
        raise FileNotFoundError("claude")

    monkeypatch.setattr(subprocess, "Popen", brak)
    assert SystemowePolecenia().uruchom(["claude"]).kod == 127
