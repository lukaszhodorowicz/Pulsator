"""Testy wersji w panelu i CLI: pole wersja w /api/stan, pasek, pulsator --version, README."""

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator import cli
from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, TESTOWA_WERSJA, nowy_dostep, zaloguj
from tests.przegladarka import Otworz

README = Path(__file__).resolve().parent.parent / "README.pl.md"


def _klient(baza: Baza) -> TestClient:
    return TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))


def test_api_stan_ma_pole_wersja(baza: Baza) -> None:
    """/api/stan: numer, commit, data commita, adres commita i chwila startu panelu."""
    dane = zaloguj(_klient(baza)).get("/api/stan").json()
    assert dane["wersja"] == {
        "numer": TESTOWA_WERSJA.numer,
        "commit": TESTOWA_WERSJA.commit,
        "data": TESTOWA_WERSJA.data,
        "adres": TESTOWA_WERSJA.adres,
        "start_panelu": TERAZ.isoformat(),
    }


def test_strona_logowania_ma_pasek_wersji_bez_startu_panelu(baza: Baza) -> None:
    tresc = _klient(baza).get("/logowanie").text
    assert 'class="pasek-wersji"' in tresc
    assert f">{TESTOWA_WERSJA.commit}</a>" in tresc
    assert napisy()["wersja_panel_od"].split("{")[0] not in tresc


def test_pasek_wersji_w_panelu_pokazuje_commit(otworz: Otworz) -> None:
    """Na dole panelu stały pasek: numer, commit jako odnośnik, data commita, start panelu."""
    s = otworz()
    s.wait_for_selector("#pasek-wersji a")
    tekst = s.inner_text("#pasek-wersji")
    assert tekst.startswith(f"Pulsator {TESTOWA_WERSJA.numer} · {TESTOWA_WERSJA.commit} · z ")
    assert napisy()["wersja_panel_od"].split("{")[0] in tekst
    assert s.get_attribute("#pasek-wersji a", "href") == TESTOWA_WERSJA.adres
    assert s.eval_on_selector("#pasek-wersji", "e => getComputedStyle(e).position") == "fixed"


def test_pulsator_version_wypisuje_wersje(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as wyjscie:
        cli.main(["--version"])
    assert wyjscie.value.code == 0
    wydruk = capsys.readouterr().out
    assert wydruk.startswith(f"Pulsator {TESTOWA_WERSJA.numer} · {TESTOWA_WERSJA.commit} · z ")


def test_readme_aktualizacja_mowi_o_commicie_w_pasku() -> None:
    tekst = README.read_text(encoding="utf-8")
    sekcja = tekst[tekst.index("## Aktualizacja") : tekst.index("## Odinstalowanie")]
    assert "commit" in sekcja
    assert "pasku na dole panelu" in sekcja
