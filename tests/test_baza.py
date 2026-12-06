"""Testy bazy SQLite: schemat zakładany przy starcie."""

from pathlib import Path

from pulsator import baza as modul_bazy
from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from tests.conftest import TERAZ


def test_baza_zaklada_tabele(baza: Baza) -> None:
    assert {"maszyna", "automat", "przebieg", "grupa", "ustawienia"} <= baza.tabele()


def test_ponowne_otwarcie_nie_psuje_schematu(tmp_path: Path) -> None:
    sciezka = tmp_path / "b.sqlite"
    Baza(sciezka).zamknij()
    druga = Baza(sciezka)
    assert "automat" in druga.tabele()
    druga.zamknij()


def test_zapis_i_odczyt_automatu_z_przebiegiem(baza: Baza) -> None:
    automat = Automat(id="a1", maszyna="m", zrodlo="cron", nazwa="Kopia", polecenie="x")
    baza.zapisz_automat(automat)
    baza.dodaj_przebieg(Przebieg(automat_id="a1", start=TERAZ, wynik="udany", kod=0))
    assert baza.automaty() == [automat]
    assert baza.przebiegi("a1")[0].wynik == "udany"


def test_domyslny_plik_w_katalogu_danych(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert modul_bazy.domyslna_sciezka() == tmp_path / "pulsator" / "pulsator.sqlite"
