"""Testy odinstalowania z porządkami w crontabie: automaty użytkownika przed usługą (S48)."""

from pathlib import Path

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.instalacja.porzadki import BladPorzadkow, odinstaluj_z_porzadkami
from pulsator.model import Automat
from pulsator.sledzenie import KATALOG_KOPII
from pulsator.sledzenie_zbiorcze import sledz_wszystkie
from pulsator.sterowanie.cron import DOPISEK
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ
from tests.test_instalacja import LINUX_OK, _kontekst
from tests.test_instalacja_haslo import _cli
from tests.test_sledzenie import PROGRAM, UdawanyCrontab
from tests.test_sledzenie_zbiorcze import wstaw

CUDZY_KOMENTARZ = "# cudzy wiersz: nie ruszać  \r"
CUDZY = "0 2 * * * /usr/local/bin/obce.sh >> /tmp/obce.log 2>&1"
PIERWSZY = "*/5 * * * * /home/u/bin/pierwszy.sh -q"
DRUGI = "  15 3 * * *   cd ~/kopie && kopia.py --pelna  # Nocna kopia"
WSTRZYMANY = "30 6 * * * /bin/raport.sh  # Raport"
PRZED_PULSATOREM = (
    f"{CUDZY_KOMENTARZ}\n{PIERWSZY}\n{CUDZY}\n{DRUGI}\n#{WSTRZYMANY}{DOPISEK}\nSHELL=/bin/sh"
)
SKILL = "pulsator:raport-dnia"
WIERSZ_SKILLA = f"0 9 * * * {PROGRAM} uruchom {SKILL} # pulsator:raport-dnia"
USLUGA = ["systemctl", "--user", "disable", "--now", "pulsator.service"]


def przygotuj(baza: Baza, kod_zapisu: int = 0) -> tuple[UdawanyCrontab, list[str]]:
    """Crontab: 2 śledzone, 1 śledzony wstrzymany, automat ze skilla i 2 cudze wiersze."""
    polecenia = UdawanyCrontab(PRZED_PULSATOREM, baza.sciezka.parent / KATALOG_KOPII)
    sledzone = [
        wstaw(baza, PIERWSZY, "Pierwszy"),
        wstaw(baza, DRUGI, "Nocna kopia"),
        wstaw(baza, WSTRZYMANY, "Raport", wstrzymany=True),
    ]
    wynik = sledz_wszystkie(baza, polecenia, StalyZegar(TERAZ), sledzone, PROGRAM)
    assert [p.id for p in wynik.sledzone] == sledzone
    baza.zapisz_automat(
        Automat(id=SKILL, maszyna="m", zrodlo="pulsator", nazwa="Raport dnia", polecenie="x")
    )
    polecenia.crontab = polecenia.crontab.replace("SHELL", f"{WIERSZ_SKILLA}\nSHELL")
    polecenia.kod_zapisu = kod_zapisu
    polecenia.wywolania.clear()
    return polecenia, sledzone


def kopie(baza: Baza) -> list[Path]:
    return sorted((baza.sciezka.parent / KATALOG_KOPII).glob("*"))


def test_S48_odinstalowanie_przywraca_crontab_sprzed_pulsatora(tmp_path: Path, baza: Baza) -> None:
    """S48: cudze bajt w bajt, oryginały śledzonych, wstrzymany zakomentowany, bez skilla."""
    polecenia, sledzone = przygotuj(baza)
    przed = polecenia.crontab
    assert PROGRAM in przed and PIERWSZY not in przed
    ile_kopii = len(kopie(baza))
    wynik = odinstaluj_z_porzadkami(
        _kontekst(tmp_path, "Linux"), polecenia, baza, StalyZegar(TERAZ)
    )
    assert polecenia.crontab == PRZED_PULSATOREM
    assert f"\n#{WSTRZYMANY}{DOPISEK}\n" in polecenia.crontab
    assert WIERSZ_SKILLA not in polecenia.crontab
    assert polecenia.wywolania.count(["crontab", "-"]) == 1
    assert len(kopie(baza)) == ile_kopii + 1
    assert wynik.kopia is not None and wynik.kopia.read_bytes() == przed.encode()
    assert sorted(wynik.przywrocone) == ["Nocna kopia", "Pierwszy", "Raport"]
    assert wynik.usuniete == ["Raport dnia"]
    zapis = polecenia.wywolania.index(["crontab", "-"])
    assert polecenia.wywolania.index(USLUGA) > zapis
    assert polecenia.wywolania[zapis + 1] == ["crontab", "-l"]  # odczyt po zapisie
    for automat_id in sledzone:
        automat = baza.automat(automat_id)
        assert automat is not None and not automat.sledzony
    assert baza.polaczenie.execute("SELECT COUNT(*) FROM sledzenie_cron").fetchone()[0] == 0
    assert baza.automat(SKILL) is not None


def test_S48_nieudany_zapis_crontaba_zostawia_usluge(tmp_path: Path, baza: Baza) -> None:
    """S48: crontab - odmawia, więc usługa nie jest ruszana, a błąd zna ścieżkę kopii."""
    polecenia, sledzone = przygotuj(baza, kod_zapisu=1)
    przed = polecenia.crontab
    with pytest.raises(BladPorzadkow) as blad:
        odinstaluj_z_porzadkami(_kontekst(tmp_path, "Linux"), polecenia, baza, StalyZegar(TERAZ))
    assert USLUGA not in polecenia.wywolania
    assert all(w[0] != "systemctl" for w in polecenia.wywolania)
    assert polecenia.crontab == przed
    assert blad.value.wynik.kopia is not None and blad.value.wynik.kopia.exists()
    automat = baza.automat(sledzone[0])
    assert automat is not None and automat.sledzony


def test_S48_brak_oryginalu_nie_zmienia_crontaba(tmp_path: Path, baza: Baza) -> None:
    """S48: nakładka bez oryginału w bazie: crontab bez zapisu, usługa zostaje."""
    polecenia, _ = przygotuj(baza)
    with baza.polaczenie:
        baza.polaczenie.execute("DELETE FROM sledzenie_cron")
    with pytest.raises(BladPorzadkow, match="Pierwszy"):
        odinstaluj_z_porzadkami(_kontekst(tmp_path, "Linux"), polecenia, baza, StalyZegar(TERAZ))
    assert ["crontab", "-"] not in polecenia.wywolania
    assert USLUGA not in polecenia.wywolania


def test_S48_bez_crontaba_i_bez_programu_crontab_usuwa_usluge(tmp_path: Path, baza: Baza) -> None:
    """S48: brak crontaba albo programu crontab to nic do przywrócenia, bez zapisu i kopii."""
    for odczyt in (WynikPolecenia(1, "", "no crontab for u"), WynikPolecenia(127, "", "brak")):
        polecenia = UdawanePolecenia({("crontab", "-l"): odczyt})
        wynik = odinstaluj_z_porzadkami(
            _kontekst(tmp_path, "Linux"), polecenia, baza, StalyZegar(TERAZ)
        )
        assert wynik.kopia is None and wynik.przywrocone == [] == wynik.usuniete
        assert ["crontab", "-"] not in polecenia.wywolania
        assert USLUGA in polecenia.wywolania


def test_S48_pulsator_odinstaluj_drukuje_wynik(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S48: wydruk podaje liczbę przywróconych wierszy, usunięte wpisy z nazwami i kopię."""
    polecenia, _ = przygotuj(baza)
    _cli(monkeypatch, tmp_path, baza)
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    assert cli.main(["odinstaluj"]) == 0
    wydruk = capsys.readouterr().out
    assert "Przywrócone oryginalne wiersze crontaba śledzonych automatów: 3" in wydruk
    assert "automatów założonych przez Pulsatora: 1: Raport dnia" in wydruk
    (kopia,) = [w for w in wydruk.splitlines() if w.startswith("Kopia crontaba sprzed zmian: ")]
    assert Path(kopia.split(": ", 1)[1]).exists()


def test_S48_pulsator_odinstaluj_po_bledzie_mowi_co_zrobic(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S48: nieudany zapis daje kod 1, opis czego nie zrobiono, kopię i radę na ręczne kroki."""
    polecenia, _ = przygotuj(baza, kod_zapisu=1)
    _cli(monkeypatch, tmp_path, baza)
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    assert cli.main(["odinstaluj"]) == 1
    blad = capsys.readouterr().err
    assert "NIE został odinstalowany" in blad and "nie zapisano crontaba" in blad
    assert f"crontab {baza.sciezka.parent / KATALOG_KOPII}" in blad
    assert "Przestań śledzić" in blad and "pulsator odinstaluj" in blad
    assert all(w[0] != "systemctl" for w in polecenia.wywolania)


def test_S48_ponowna_instalacja_niczego_nie_przepina(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza
) -> None:
    """S48: `pulsator zainstaluj` po odinstalowaniu nie zapisuje crontaba; śledzenie od nowa."""
    polecenia, sledzone = przygotuj(baza)
    odinstaluj_z_porzadkami(_kontekst(tmp_path, "Linux"), polecenia, baza, StalyZegar(TERAZ))
    usluga = _cli(monkeypatch, tmp_path, baza, *LINUX_OK)
    assert cli.main(["zainstaluj"]) == 0
    assert all(w[0] != "crontab" for w in usluga.wywolania)
    automat = baza.automat(sledzone[0])
    assert automat is not None and not automat.sledzony
