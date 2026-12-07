"""Testy strony szuflady szczegółów: pliki statyczne, napisy z pl.json, obsługa 501 (S7, S8)."""

import re
from pathlib import Path
from typing import get_args

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import STANY, Wynik, Zrodlo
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
    return (STATYCZNE / "szuflada.js").read_text(encoding="utf-8")


def test_S7_strona_ma_szuflade_i_jej_skrypt(klient: TestClient) -> None:
    html = klient.get("/").text
    assert 'id="szuflada"' in html
    assert "/statyczne/szuflada.js" in html
    assert "/statyczne/szuflada.css" in html


def test_pliki_szuflady_sa_podawane(klient: TestClient) -> None:
    js = klient.get("/statyczne/szuflada.js")
    css = klient.get("/statyczne/szuflada.css")
    assert js.status_code == 200 and "otworzSzuflade" in js.text
    assert css.status_code == 200 and ".szuflada" in css.text


def test_S8_api_napisy_zwraca_plik_pl(klient: TestClient) -> None:
    assert klient.get("/api/napisy").json() == napisy()


def test_S8_kazdy_napis_szuflady_ma_klucz_w_pl_json() -> None:
    uzyte = set(re.findall(r"\bN\.(\w+)", _js()))
    assert uzyte, "szuflada nie bierze napisów z pl.json"
    assert uzyte <= set(napisy()), uzyte - set(napisy())


def test_S8_skrypt_szuflady_nie_ma_wpisanych_polskich_napisow() -> None:
    kod = [linia for linia in _js().splitlines() if not linia.strip().startswith(("//", "/*", "*"))]
    assert not [linia for linia in kod if POLSKIE.search(linia)]


def test_S7_przyciski_wolaja_endpointy_akcji_i_obsluguja_501() -> None:
    js = _js()
    for akcja in ["uruchom", "wstrzymaj", "wznow", "sledz", "poziom-zgody"]:
        assert f'data-akcja="{akcja}"' in js
    assert "/api/automat/${encodeURIComponent(a.id)}/${nazwa}" in js
    assert "501" in js and "N.akcja_niegotowa" in js


def test_zmiana_zgody_ostrzega_przed_bypass() -> None:
    js = _js()
    assert "bypassPermissions" in js and "N.zgoda_ostrzezenie_bypass" in js


def test_S8_napisy_wynikow_stanow_zrodel_i_akcji_sa_w_pl_json() -> None:
    n = napisy()
    klucze = (
        [f"wynik_{w}" for w in get_args(Wynik)]
        + [f"stan_{s}" for s in STANY]
        + [f"rodzaj_{z}" for z in get_args(Zrodlo)]
        + [f"zgoda_{z}" for z in ["auto", "dontAsk", "acceptEdits", "bypassPermissions"]]
        + [
            f"akcja_ok_{a}"
            for a in ["uruchom", "wstrzymaj", "wznow", "sledz", "przestan_sledzic", "poziom_zgody"]
        ]
    )
    assert [k for k in klucze if k not in n] == []
