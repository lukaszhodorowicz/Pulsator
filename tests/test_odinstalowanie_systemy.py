"""Testy odinstalowania z porządkami na Macu, Windowsie i na zdalnym komputerze przez SSH (S48)."""

import plistlib
from pathlib import Path

import pytest

from pulsator.baza import Baza
from pulsator.instalacja.porzadki import BladPorzadkow, odinstaluj_z_porzadkami
from pulsator.model import Automat
from pulsator.sledzenie import KATALOG_KOPII
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ
from tests.test_instalacja import OK, _kontekst
from tests.test_komputer_dodaj import Glowny, glowny  # noqa: F401
from tests.test_sledzenie import UdawanyCrontab
from tests.udawany_zdalny import przygotuj_zdalny

SKILL = "pulsator:raport-dnia"
ZADANIE = "\\Pulsator\\raport-dnia"
CUDZY = "0 2 * * * /usr/local/bin/obce.sh\n"


def _skill(baza: Baza) -> None:
    baza.zapisz_automat(
        Automat(id=SKILL, maszyna="m", zrodlo="pulsator", nazwa="Raport dnia", polecenie="x")
    )


def test_S48_mac_usuwa_plist_automatu_ze_skilla_przed_usluga(tmp_path: Path, baza: Baza) -> None:
    """S48: plist automatu ze skilla znika (bootout i plik), definicja zostaje, potem usługa."""
    _skill(baza)
    katalog = tmp_path / "dom" / "Library" / "LaunchAgents"
    katalog.mkdir(parents=True)
    plik = katalog / "pl.pulsator.raport-dnia.plist"
    plik.write_bytes(plistlib.dumps({"Label": "pl.pulsator.raport-dnia"}))
    cudzy = katalog / "com.example.cudzy.plist"
    cudzy.write_bytes(plistlib.dumps({"Label": "com.example.cudzy"}))
    polecenia = UdawanyCrontab(CUDZY, baza.sciezka.parent / KATALOG_KOPII)
    wynik = odinstaluj_z_porzadkami(
        _kontekst(tmp_path, "Darwin"), polecenia, baza, StalyZegar(TERAZ)
    )
    assert not plik.exists() and cudzy.exists()
    assert wynik.usuniete == ["Raport dnia"] and wynik.kopia is None
    assert polecenia.crontab == CUDZY and ["crontab", "-"] not in polecenia.wywolania
    wpis = polecenia.wywolania.index(["launchctl", "bootout", "gui/501/pl.pulsator.raport-dnia"])
    assert polecenia.wywolania.index(["launchctl", "bootout", "gui/501/pl.pulsator.panel"]) > wpis
    assert baza.automat(SKILL) is not None


def test_S48_windows_usuwa_zadanie_automatu_ze_skilla_przed_usluga(
    tmp_path: Path, baza: Baza
) -> None:
    """S48: zadanie \\Pulsator\\<id> automatu ze skilla znika przed usługą; crona nie ma."""
    _skill(baza)
    polecenia = UdawanePolecenia(
        {
            ("schtasks", "/query", "/tn", ZADANIE): OK,
            ("schtasks", "/delete", "/tn", ZADANIE, "/f"): OK,
            ("schtasks", "/Delete", "/TN", "Pulsator", "/F"): OK,
        }
    )
    wynik = odinstaluj_z_porzadkami(
        _kontekst(tmp_path, "Windows"), polecenia, baza, StalyZegar(TERAZ)
    )
    assert wynik.usuniete == ["Raport dnia"]
    assert polecenia.wywolania == [
        ["schtasks", "/query", "/tn", ZADANIE],
        ["schtasks", "/delete", "/tn", ZADANIE, "/f"],
        ["schtasks", "/End", "/TN", "Pulsator"],
        ["schtasks", "/Delete", "/TN", "Pulsator", "/F"],
    ]
    assert baza.automat(SKILL) is not None


def test_S48_windows_nieudane_usuniecie_zostawia_usluge(tmp_path: Path, baza: Baza) -> None:
    """S48: schtasks odmawia usunięcia wpisu, więc usługa Pulsatora zostaje."""
    _skill(baza)
    polecenia = UdawanePolecenia(
        {
            ("schtasks", "/query", "/tn", ZADANIE): OK,
            ("schtasks", "/delete", "/tn", ZADANIE, "/f"): WynikPolecenia(1, "", "Odmowa"),
        }
    )
    with pytest.raises(BladPorzadkow, match="Raport dnia"):
        odinstaluj_z_porzadkami(_kontekst(tmp_path, "Windows"), polecenia, baza, StalyZegar(TERAZ))
    assert all("Pulsator" != w[-1] and "/End" not in w for w in polecenia.wywolania)


def test_S48_zdalne_odinstalowanie_pokazuje_wydruk_tamtego_komputera(glowny: Glowny) -> None:  # noqa: F811
    """S48: `komputer usun --odinstaluj` pokazuje, co tamten komputer przywrócił i usunął."""
    przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps")[0] == 0
    kod, wydruk, blad = glowny.komputer("usun", "vps", "--odinstaluj")
    assert kod == 0, blad
    assert "Przywrócone oryginalne wiersze crontaba śledzonych automatów: 0" in wydruk
    assert "automatów założonych przez Pulsatora: 0" in wydruk
    assert wydruk.index("Crontab bez zmian") < wydruk.index("dane i hasło tam zostały")
