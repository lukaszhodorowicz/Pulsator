"""Testy aplikacji panelu: strona, stan, grupy, chowanie i zaślepki 501 (S11, S12, S23)."""

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ


@pytest.fixture
def klient(baza: Baza) -> TestClient:
    return TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ)))


def _dodaj(baza: Baza, id_: str = "a1", nazwa: str = "Kopia", grupa: str = "Kopie") -> Automat:
    a = Automat(id=id_, maszyna="m", zrodlo="cron", nazwa=nazwa, polecenie="x", grupa=grupa)
    baza.zapisz_automat(a)
    return a


def test_strona_glowna_ma_naglowek(klient: TestClient) -> None:
    odp = klient.get("/")
    assert odp.status_code == 200
    assert "Pulsator" in odp.text


def test_api_stan_dla_pustej_bazy(klient: TestClient) -> None:
    odp = klient.get("/api/stan")
    assert odp.status_code == 200
    dane = odp.json()
    assert dane["automaty"] == []
    assert dane["schowane"] == []
    assert dane["grupy"] == []


def test_S23_api_zmiana_grupy_i_nowa_wlasna_grupa(klient: TestClient, baza: Baza) -> None:
    """S23: POST /api/automat/{id}/grupa przenosi automat do innej albo nowej grupy."""
    from pulsator.grupy import zapisz_wykryty

    _dodaj(baza, id_="cron:abc", grupa="Kopie")
    odp = klient.post("/api/automat/cron:abc/grupa", json={"grupa": "  Moja grupa  "})
    assert odp.status_code == 200
    assert odp.json() == {"id": "cron:abc", "grupa": "Moja grupa"}

    # Ponowne wykrycie nie nadpisuje grupy ustawionej przez API
    zapisz_wykryty(
        baza,
        Automat(
            id="cron:abc", maszyna="m", zrodlo="cron", nazwa="Kopia", polecenie="restic backup"
        ),
    )

    stan = klient.get("/api/stan").json()
    assert stan["automaty"][0]["grupa"] == "Moja grupa"
    assert "Moja grupa" in stan["grupy"]


def test_api_grupa_bledy_walidacji_i_404(klient: TestClient, baza: Baza) -> None:
    _dodaj(baza, id_="a1")
    assert klient.post("/api/automat/brak/grupa", json={"grupa": "Poczta"}).status_code == 404
    assert klient.post("/api/automat/a1/grupa", json={"grupa": "   "}).status_code == 400
    assert klient.post("/api/automat/a1/grupa", json={"grupa": 123}).status_code == 400
    assert klient.post("/api/automat/a1/grupa", json={}).status_code == 400
    assert klient.post("/api/automat/a1/grupa", json=["Poczta"]).status_code == 400
    assert klient.post("/api/automat/a1/grupa", content="zly json").status_code == 400


def test_S11_S12_api_schowaj_i_odkryj(klient: TestClient, baza: Baza) -> None:
    """S11, S12: /schowaj usuwa z automatów do schowanych, /odkryj przywraca na listę."""
    _dodaj(baza, id_="a1", nazwa="Nocna kopia", grupa="Kopie")
    _dodaj(baza, id_="a2", nazwa="Poczta", grupa="Poczta")

    odp = klient.post("/api/automat/a1/schowaj")
    assert odp.status_code == 200
    assert odp.json() == {"id": "a1", "schowany": True}

    stan = klient.get("/api/stan").json()
    assert [a["id"] for a in stan["automaty"]] == ["a2"]
    assert [s["id"] for s in stan["schowane"]] == ["a1"]

    odp2 = klient.post("/api/automat/a1/odkryj")
    assert odp2.status_code == 200
    assert odp2.json() == {"id": "a1", "schowany": False}

    stan2 = klient.get("/api/stan").json()
    assert {a["id"] for a in stan2["automaty"]} == {"a1", "a2"}
    assert stan2["schowane"] == []


def test_api_schowaj_i_odkryj_404_dla_nieznanego(klient: TestClient) -> None:
    assert klient.post("/api/automat/nie-ma/schowaj").status_code == 404
    assert klient.post("/api/automat/nie-ma/odkryj").status_code == 404


ZASLEPKI = [
    ("GET", "/api/automat/a1"),
    ("GET", "/api/skille"),
    ("POST", "/api/automaty"),
] + [
    ("POST", f"/api/automat/a1/{akcja}")
    for akcja in [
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
