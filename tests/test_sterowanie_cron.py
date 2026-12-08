"""Testy sterowania cronem: uruchom przez nakładkę, wstrzymaj i wznów przez kopię crontaba."""

from pathlib import Path

import pytest

from pulsator.model import Automat
from pulsator.sterowanie import BladSterowania
from pulsator.sterowanie.cron import DOPISEK, SterownikCron
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron
from tests.conftest import TERAZ

OK = WynikPolecenia(0, "", "")
WIERSZ_KOPII = "30 2 * * * /home/u/kopia.sh # Nocna kopia"
WIERSZ_POCZTY = "*/5 * * * * python3 /home/u/wysylka.py"
CRONTAB = f"MAILTO=u\n# moj komentarz\n{WIERSZ_KOPII}\n{WIERSZ_POCZTY}\n"


def _automaty(crontab: str) -> list[Automat]:
    system = UdawanePolecenia({("crontab", "-l"): WynikPolecenia(0, crontab, "")})
    return ZrodloCron(system, StalyZegar(TERAZ), maszyna="m", uzytkownik="u").automaty()


def _sterownik(tmp_path: Path, crontab: str = CRONTAB) -> tuple[SterownikCron, UdawanePolecenia]:
    system = UdawanePolecenia(
        {
            ("crontab", "-l"): WynikPolecenia(0, crontab, ""),
            ("crontab", str(tmp_path / "crontab-nowy.txt")): OK,
        }
    )
    sterownik = SterownikCron(
        system, StalyZegar(TERAZ), katalog_kopii=tmp_path, python="/opt/py", uzytkownik="u"
    )
    return sterownik, system


def _kopia(tmp_path: Path) -> Automat:
    return next(a for a in _automaty(CRONTAB) if a.nazwa == "Nocna kopia")


def test_S30_uruchom_wola_nakladke_w_tle(tmp_path: Path) -> None:
    """S30: »Uruchom teraz« puszcza `pulsator uruchom <id>` w tle, nie zmienia crontaba."""
    sterownik, system = _sterownik(tmp_path)
    a = _kopia(tmp_path)
    system.wyniki[tuple(sterownik.polecenie_w_tle(a))] = OK
    sterownik.uruchom(a)
    (wywolanie,) = system.wywolania
    assert wywolanie[:2] == ["sh", "-c"]
    assert "nohup" in wywolanie[2] and wywolanie[2].rstrip().endswith("&")
    assert wywolanie[3:] == ["/opt/py", a.id]
    assert "-m pulsator uruchom" in wywolanie[2]


def test_S31_wstrzymaj_zakomentowuje_wiersz_z_dopiskiem_przez_kopie(tmp_path: Path) -> None:
    """S31: »Wstrzymaj« zakomentowuje tylko wiersz automatu; zapis idzie z pliku kopii."""
    sterownik, system = _sterownik(tmp_path)
    sterownik.wstrzymaj(_kopia(tmp_path))
    assert system.wywolania[-1] == ["crontab", str(tmp_path / "crontab-nowy.txt")]
    nowy = (tmp_path / "crontab-nowy.txt").read_text(encoding="utf-8")
    assert nowy == f"MAILTO=u\n# moj komentarz\n#{WIERSZ_KOPII}{DOPISEK}\n{WIERSZ_POCZTY}\n"
    assert DOPISEK == " # pulsator-wstrzymany"
    zapasowe = sorted(tmp_path.glob("crontab-2026*.txt"))
    assert [p.read_text(encoding="utf-8") for p in zapasowe] == [CRONTAB]
    assert [a.nazwa for a in _automaty(nowy)] == ["wysylka"]


def test_S31_wznow_przywraca_wiersz_bez_zmian(tmp_path: Path) -> None:
    """S31: »Wznów« przywraca dokładnie pierwotny wiersz i automat wraca z tym samym id."""
    a = _kopia(tmp_path)
    wstrzymany = CRONTAB.replace(WIERSZ_KOPII, f"#{WIERSZ_KOPII}{DOPISEK}")
    sterownik, system = _sterownik(tmp_path, wstrzymany)
    sterownik.wznow(a)
    assert system.wywolania[-1] == ["crontab", str(tmp_path / "crontab-nowy.txt")]
    assert (tmp_path / "crontab-nowy.txt").read_text(encoding="utf-8") == CRONTAB
    assert a.id in {x.id for x in _automaty(CRONTAB)}


def test_wstrzymaj_nieznanego_wpisu_nie_zapisuje_crontaba(tmp_path: Path) -> None:
    sterownik, system = _sterownik(tmp_path)
    obcy = Automat(id="cron:nieznany", maszyna="m", zrodlo="cron", nazwa="x", polecenie="x")
    with pytest.raises(BladSterowania):
        sterownik.wstrzymaj(obcy)
    assert all(w[:2] != ["crontab", str(tmp_path / "crontab-nowy.txt")] for w in system.wywolania)
    assert not (tmp_path / "crontab-nowy.txt").exists()


def test_wznow_niewstrzymanego_wpisu_daje_blad(tmp_path: Path) -> None:
    sterownik, system = _sterownik(tmp_path)
    with pytest.raises(BladSterowania):
        sterownik.wznow(_kopia(tmp_path))
    assert ["crontab", str(tmp_path / "crontab-nowy.txt")] not in system.wywolania


def test_nieudany_zapis_crontaba_daje_blad(tmp_path: Path) -> None:
    sterownik, system = _sterownik(tmp_path)
    system.wyniki[("crontab", str(tmp_path / "crontab-nowy.txt"))] = WynikPolecenia(
        1, "", "errors in crontab file"
    )
    with pytest.raises(BladSterowania, match="errors in crontab file"):
        sterownik.wstrzymaj(_kopia(tmp_path))


def test_nieczytelny_crontab_nie_jest_nadpisywany(tmp_path: Path) -> None:
    sterownik, system = _sterownik(tmp_path)
    system.wyniki[("crontab", "-l")] = WynikPolecenia(1, "", "permission denied")
    with pytest.raises(BladSterowania):
        sterownik.wstrzymaj(_kopia(tmp_path))
    assert not (tmp_path / "crontab-nowy.txt").exists()
