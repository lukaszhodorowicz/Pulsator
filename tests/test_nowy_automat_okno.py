"""Testy okna nowego automatu: HTML, pliki statyczne, napisy z pl.json (S24, S25, S28, S29, S8)."""

import re
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj

STATYCZNE = Path(__file__).parent.parent / "pulsator" / "panel" / "statyczne"
POLSKIE = re.compile("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")


@pytest.fixture
def klient(baza: Baza) -> TestClient:
    return zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))
    )


def _js() -> str:
    return (STATYCZNE / "nowy_automat.js").read_text(encoding="utf-8")


def test_S24_strona_ma_przycisk_i_okno_nowego_automatu(klient: TestClient) -> None:
    html = klient.get("/").text
    assert 'id="nowy"' in html
    assert 'id="tlo-okna"' in html
    assert "/statyczne/nowy_automat.js" in html
    assert "/statyczne/nowy_automat.css" in html


def test_pliki_okna_sa_podawane(klient: TestClient) -> None:
    js = klient.get("/statyczne/nowy_automat.js")
    css = klient.get("/statyczne/nowy_automat.css")
    assert js.status_code == 200 and "otworzOknoNowego" in js.text
    assert css.status_code == 200 and ".okno" in css.text


def test_S8_kazdy_napis_okna_ma_klucz_w_pl_json() -> None:
    uzyte = set(re.findall(r"\bN\.(\w+)", _js()))
    assert uzyte, "okno nie bierze napisów z pl.json"
    assert uzyte <= set(napisy()), uzyte - set(napisy())


def test_S8_skrypt_okna_nie_ma_wpisanych_polskich_napisow() -> None:
    kod = [linia for linia in _js().splitlines() if not linia.strip().startswith(("//", "/*", "*"))]
    assert not [linia for linia in kod if POLSKIE.search(linia)]


def test_S24_S25_S28_S29_okno_ma_wszystkie_elementy_ze_szkicu_i_ostrzezenie() -> None:
    """S24, S25, S28, S29: skille, co ma zrobić, 3 tryby, grupa, auto, ostrzeżenie, podsumowanie."""
    js = _js()
    assert "/api/skille" in js
    assert "/api/automaty" in js
    assert "co_ma_zrobic" in js
    for tryb in ("dzien", "co", "dni"):
        assert f'data-tryb="{tryb}"' in js
    assert "nowa-grupa" in js
    assert "'auto'" in js
    for poziom in ("auto", "dontAsk", "acceptEdits", "bypassPermissions"):
        assert poziom in js
    assert "N.zgoda_ostrzezenie_bypass" in js
    assert "podsumowanie" in js
