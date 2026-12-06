"""Testy warstwy dostępu do systemu."""

import subprocess
from subprocess import CompletedProcess

from pytest import MonkeyPatch

from pulsator.system import SystemowePolecenia, UdawanePolecenia, WynikPolecenia


def test_udawane_polecenia_zwracaja_przygotowany_wynik() -> None:
    p = UdawanePolecenia({("crontab", "-l"): WynikPolecenia(0, "* * * * * x\n", "")})
    assert p.uruchom(["crontab", "-l"]).wyjscie == "* * * * * x\n"
    assert p.wywolania == [["crontab", "-l"]]


def test_nieznane_polecenie_zwraca_blad() -> None:
    assert UdawanePolecenia().uruchom(["systemctl"]).kod == 127


def test_systemowe_polecenia_dekoduja_strone_kodowa_konsoli(monkeypatch: MonkeyPatch) -> None:
    """Wydruk schtasks w stronie kodowej konsoli (cp852) dekodowany bez krzaków."""

    def udawany_run(polecenie: list[str], **_: object) -> CompletedProcess[bytes]:
        return CompletedProcess(polecenie, 0, "Żaneta zażółć".encode("cp852"), b"")

    monkeypatch.setattr(subprocess, "run", udawany_run)
    wynik = SystemowePolecenia().uruchom(["schtasks"], kodowanie="cp852")
    assert wynik.wyjscie == "Żaneta zażółć"
    assert SystemowePolecenia().uruchom(["x"], kodowanie="brak-takiego").kod == 0
