"""Testy warstwy dostępu do systemu."""

from pulsator.system import UdawanePolecenia, WynikPolecenia


def test_udawane_polecenia_zwracaja_przygotowany_wynik() -> None:
    p = UdawanePolecenia({("crontab", "-l"): WynikPolecenia(0, "* * * * * x\n", "")})
    assert p.uruchom(["crontab", "-l"]).wyjscie == "* * * * * x\n"
    assert p.wywolania == [["crontab", "-l"]]


def test_nieznane_polecenie_zwraca_blad() -> None:
    assert UdawanePolecenia().uruchom(["systemctl"]).kod == 127
