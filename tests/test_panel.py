"""Testy aplikacji panelu: strona, stan i zaślepki 501."""

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ


@pytest.fixture
def klient(baza: Baza) -> TestClient:
    return TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ)))


def test_strona_glowna_ma_naglowek(klient: TestClient) -> None:
    odp = klient.get("/")
    assert odp.status_code == 200
    assert "Pulsator" in odp.text


def test_api_stan_dla_pustej_bazy(klient: TestClient) -> None:
    odp = klient.get("/api/stan")
    assert odp.status_code == 200
    assert odp.json()["automaty"] == []


ZASLEPKI = [
    ("GET", "/api/automat/a1"),
    ("GET", "/api/skille"),
    ("POST", "/api/automaty"),
] + [
    ("POST", f"/api/automat/a1/{akcja}")
    for akcja in [
        "grupa",
        "schowaj",
        "odkryj",
        "uruchom",
        "wstrzymaj",
        "wznow",
        "sledz",
        "poziom-zgody",
    ]
]


@pytest.mark.parametrize(("metoda", "adres"), ZASLEPKI)
def test_zaslepki_zwracaja_501(klient: TestClient, metoda: str, adres: str) -> None:
    assert klient.request(metoda, adres).status_code == 501
