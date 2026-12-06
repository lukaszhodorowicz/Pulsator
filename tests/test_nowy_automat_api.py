"""Testy POST /api/automaty: zapis ze skilla, Harmonogram.zapisz i zgody (S25, S28, S29)."""

from typing import Any

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.model import Automat
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj


@pytest.fixture
def harmonogram() -> UdawanyHarmonogram:
    return UdawanyHarmonogram()


@pytest.fixture
def klient(baza: Baza, harmonogram: UdawanyHarmonogram) -> TestClient:
    return zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza, zegar=StalyZegar(TERAZ), harmonogram=harmonogram, dostep=nowy_dostep()
            )
        )
    )


def test_S25_S28_dodanie_automatu_ze_skilla_i_domyslne_auto(
    klient: TestClient, baza: Baza, harmonogram: UdawanyHarmonogram
) -> None:
    """S25, S28: POST /api/automaty zapisuje automat (zrodlo pulsator, zgoda auto),
    woła Harmonogram.zapisz i pokazuje go w grupie jako czeka."""
    odp = klient.post(
        "/api/automaty",
        json={
            "skill": "inbox",
            "co_ma_zrobic": "  Sprawdź dwie skrzynki  ",
            "pora": {"tryb": "dzien", "godzina": "07:00"},
            "grupa": "Poczta",
        },
    )
    assert odp.status_code == 201
    dane = odp.json()
    assert dane["id"].startswith("pulsator:")
    assert dane["zrodlo"] == "pulsator"
    assert dane["skill"] == "inbox"
    assert dane["co_ma_zrobic"] == "Sprawdź dwie skrzynki"
    assert dane["grupa"] == "Poczta"
    assert dane["kiedy"] == "codziennie 07:00"
    assert dane["wzor"] == "0 7 * * *"
    assert dane["poziom_zgody"] == "auto"
    assert dane["stan"] == "czeka"

    assert harmonogram.wywolania == [("zapisz", dane["id"])]

    zapisany = baza.automat(dane["id"])
    assert zapisany is not None
    assert zapisany.zrodlo == "pulsator"
    assert zapisany.sledzony is True
    assert zapisany.grupa_uzytkownika is True
    assert zapisany.poziom_zgody == "auto"
    assert zapisany.skill == "inbox"
    assert zapisany.co_ma_zrobic == "Sprawdź dwie skrzynki"

    stan = klient.get("/api/stan").json()
    assert "Poczta" in stan["grupy"]
    (wiersz,) = stan["automaty"]
    assert wiersz["id"] == dane["id"]
    assert wiersz["grupa"] == "Poczta"
    assert wiersz["stan"] == "czeka"
    assert wiersz["skill"] == "inbox"
    assert wiersz["poziom_zgody"] == "auto"


def test_S25_nowa_grupa_i_wiele_automatow_tego_samego_skilla(
    klient: TestClient, baza: Baza, harmonogram: UdawanyHarmonogram
) -> None:
    """S25: tworzy nową grupę oraz pozwala na kilka automatów dla jednego skilla."""
    odp1 = klient.post(
        "/api/automaty",
        json={
            "skill": "inbox",
            "co_ma_zrobic": "Skrzynka prywatna",
            "pora": {"tryb": "co", "co": 30, "jednostka": "min"},
            "grupa": "Moja nowa grupa",
        },
    )
    odp2 = klient.post(
        "/api/automaty",
        json={
            "skill": "inbox",
            "co_ma_zrobic": "Skrzynka firmowa",
            "pora": {"tryb": "dni", "dni": ["pn", "sr", "pt"], "godzina": "08:30"},
            "grupa": "Moja nowa grupa",
        },
    )
    assert odp1.status_code == 201 and odp2.status_code == 201
    assert odp1.json()["id"] != odp2.json()["id"]
    assert odp1.json()["kiedy"] == "co 30 min"
    assert odp2.json()["kiedy"] == "w poniedziałki, w środy, w piątki 08:30"
    assert "Moja nowa grupa" in baza.grupy()
    assert len(harmonogram.wywolania) == 2


@pytest.mark.parametrize("poziom", ["auto", "dontAsk", "acceptEdits", "bypassPermissions"])
def test_S28_S29_dozwolone_poziomy_zgody(klient: TestClient, baza: Baza, poziom: str) -> None:
    """S28, S29: przyjmuje cztery dozwolone poziomy zgody."""
    odp = klient.post(
        "/api/automaty",
        json={
            "skill": "inbox",
            "pora": {"tryb": "dzien", "godzina": "07:00"},
            "grupa": "Poczta",
            "poziom_zgody": poziom,
        },
    )
    assert odp.status_code == 201
    assert odp.json()["poziom_zgody"] == poziom
    automat = baza.automat(odp.json()["id"])
    assert automat is not None and automat.poziom_zgody == poziom


@pytest.mark.parametrize("poziom", ["manual", "plan", "pelny", "", 123])
def test_S28_odrzuca_niedozwolony_poziom_zgody(
    klient: TestClient, baza: Baza, harmonogram: UdawanyHarmonogram, poziom: Any
) -> None:
    """S28: manual, plan i nieznane poziomy zgody są odrzucane z kodem 400."""
    odp = klient.post(
        "/api/automaty",
        json={
            "skill": "inbox",
            "pora": {"tryb": "dzien", "godzina": "07:00"},
            "grupa": "Poczta",
            "poziom_zgody": poziom,
        },
    )
    assert odp.status_code == 400
    assert odp.json()["blad"]
    assert baza.automaty() == []
    assert harmonogram.wywolania == []


def test_puste_co_ma_zrobic_zapisuje_none(klient: TestClient, baza: Baza) -> None:
    odp = klient.post(
        "/api/automaty",
        json={
            "skill": "cashflow",
            "co_ma_zrobic": "   ",
            "pora": {"tryb": "co", "co": 2, "jednostka": "godz"},
            "grupa": "Finanse",
        },
    )
    assert odp.status_code == 201
    assert odp.json()["co_ma_zrobic"] is None
    automat = baza.automat(odp.json()["id"])
    assert automat is not None and automat.co_ma_zrobic is None


@pytest.mark.parametrize(
    "ladunek",
    [
        {},
        {"skill": "   ", "pora": {"tryb": "dzien", "godzina": "07:00"}, "grupa": "Inne"},
        {"skill": "a\nb", "pora": {"tryb": "dzien", "godzina": "07:00"}, "grupa": "Inne"},
        {"skill": "inbox", "pora": {"tryb": "dzien", "godzina": "25:00"}, "grupa": "Inne"},
        {"skill": "inbox", "pora": {"tryb": "co", "co": 0, "jednostka": "min"}, "grupa": "Inne"},
        {"skill": "inbox", "pora": {"tryb": "dni", "dni": [], "godzina": "07:00"}, "grupa": "Inne"},
        {"skill": "inbox", "pora": {"tryb": "dzien", "godzina": "07:00"}, "grupa": "   "},
        {"skill": "inbox", "co_ma_zrobic": 123, "pora": {"tryb": "dzien", "godzina": "07:00"}},
        ["lista"],
    ],
)
def test_walidacja_api_automaty(
    klient: TestClient, baza: Baza, harmonogram: UdawanyHarmonogram, ladunek: Any
) -> None:
    odp = klient.post("/api/automaty", json=ladunek)
    assert odp.status_code == 400
    assert odp.json()["blad"]
    assert baza.automaty() == []
    assert harmonogram.wywolania == []


def test_api_automaty_zly_json(klient: TestClient, harmonogram: UdawanyHarmonogram) -> None:
    odp = klient.post("/api/automaty", content="to nie jest json")
    assert odp.status_code == 400
    assert harmonogram.wywolania == []


def test_dodanie_automatu_nie_zmienia_cudzych(
    klient: TestClient, baza: Baza, harmonogram: UdawanyHarmonogram
) -> None:
    cudzy = Automat(id="cron:1", maszyna="m", zrodlo="cron", nazwa="Kopia", polecenie="restic")
    baza.zapisz_automat(cudzy)
    odp = klient.post(
        "/api/automaty",
        json={"skill": "inbox", "pora": {"tryb": "dzien", "godzina": "07:00"}, "grupa": "Poczta"},
    )
    assert odp.status_code == 201
    assert baza.automat("cron:1") == cudzy
    assert harmonogram.wywolania == [("zapisz", odp.json()["id"])]
