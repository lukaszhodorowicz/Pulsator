"""Testy wydajności API i stronicowania szczegółów na bazie 60 automatów z 30 dni (S1, S6, S7)."""

import time
from datetime import timedelta
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.panel import utworz_aplikacje
from pulsator.system import UdawanePolecenia
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj

GRUPY = ["Poczta", "Kopie", "Forum", "Inne", "System", "Raporty"]


def wypelnij_duza_baze(baza: Baza) -> None:
    """60 automatów i 30 dni historii, w tym jeden automat co minutę (43 200 przebiegów)."""
    for i in range(60):
        aid = "cron:notatki" if i == 0 else f"cron:a{i:02d}"
        nazwa = "notatki" if i == 0 else f"Automat {i:02d}"
        co_min = 1 if i == 0 else (15 if i < 11 else (60 if i < 31 else 1440))
        baza.zapisz_automat(
            Automat(
                id=aid,
                maszyna="laptop",
                zrodlo="cron",
                nazwa=nazwa,
                polecenie=f"/usr/local/bin/{nazwa}",
                harmonogram_slowami="co minutę" if co_min == 1 else f"co {co_min} min",
                grupa=GRUPY[i % len(GRUPY)],
            )
        )
        ile = (30 * 24 * 60) // co_min
        wiersze = []
        terminy = []
        for k in range(ile):
            start = (TERAZ - timedelta(minutes=co_min * (k + 1))).isoformat()
            wynik = "blad" if k % 500 == 1 else "udany"
            kod = 1 if wynik == "blad" else 0
            wiersze.append((aid, start, wynik, None, kod, 1.5, None, None, "zrodlo"))
            if k < (24 * 60) // co_min:
                terminy.append((aid, start))
        for k in range((12 * 60) // co_min):
            terminy.append((aid, (TERAZ + timedelta(minutes=co_min * k)).isoformat()))
        with baza.polaczenie:
            baza.polaczenie.executemany(
                "INSERT INTO przebieg"
                " (automat_id, start, wynik, koniec, kod, czas_s, powod, koniec_wydruku,"
                " pochodzenie) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                wiersze,
            )
            baza.polaczenie.executemany(
                "INSERT OR IGNORE INTO termin (automat_id, chwila) VALUES (?, ?)",
                terminy,
            )


@pytest.fixture(scope="module")
def duza_baza(tmp_path_factory: pytest.TempPathFactory) -> Baza:
    sciezka: Path = tmp_path_factory.mktemp("duza_baza") / "pulsator.sqlite"
    b = Baza(sciezka)
    wypelnij_duza_baze(b)
    return b


@pytest.fixture(scope="module")
def duzy_klient(duza_baza: Baza) -> TestClient:
    return zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=duza_baza,
                zegar=StalyZegar(TERAZ),
                dostep=nowy_dostep(),
                polecenia=UdawanePolecenia(),  # klient żyje dłużej niż blokada jednego testu
            )
        )
    )


def test_S1_S6_api_stan_ponizej_0_2_s_na_60_automatach(duzy_klient: TestClient) -> None:
    """S1, S6: GET /api/stan na 60 automatach i 30 dniach historii trwa poniżej 0,2 s."""
    start = time.perf_counter()
    odp = duzy_klient.get("/api/stan")
    czas_s = time.perf_counter() - start
    assert odp.status_code == 200
    assert czas_s < 0.2, f"GET /api/stan trwał {czas_s:.3f} s (limit 0,2 s)"
    dane = odp.json()
    assert len(dane["automaty"]) == 60
    notatki = next(a for a in dane["automaty"] if a["id"] == "cron:notatki")
    assert notatki["razem7"] == 7 * 24 * 60
    assert len(notatki["seria"]) == 30
    assert len(notatki["os"]) == 96
    assert sum(sum(k) for k in notatki["os"]) == 24 * 60
    assert len(notatki["przyszle"]) == 48
    assert sum(notatki["przyszle"]) == 12 * 60


def test_S7_api_automat_co_minute_ponizej_0_1_s(duzy_klient: TestClient) -> None:
    """S7: GET /api/automat/{id} dla automatu co minutę (43 200 przebiegów) trwa poniżej 0,1 s."""
    start = time.perf_counter()
    odp = duzy_klient.get("/api/automat/cron:notatki")
    czas_s = time.perf_counter() - start
    assert odp.status_code == 200
    assert czas_s < 0.1, f"GET /api/automat/cron:notatki trwał {czas_s:.3f} s (limit 0,1 s)"
    dane = odp.json()
    assert len(dane["przebiegi"]) == 30
    assert dane["ma_wiecej"] is True
    assert dane["liczby7"]["razem"] == 7 * 24 * 60


def test_S7_stronicowanie_przebiegow_w_api_automatu(duzy_klient: TestClient) -> None:
    """S7: parametr pomin i limit zwraca kolejne starsze przebiegi bez powtórzeń."""
    pierwsza = duzy_klient.get("/api/automat/cron:notatki").json()
    druga = duzy_klient.get("/api/automat/cron:notatki?pomin=30&limit=50").json()
    assert len(pierwsza["przebiegi"]) == 30
    assert len(druga["przebiegi"]) == 50
    assert druga["ma_wiecej"] is True
    czasy1 = [p["t"] for p in pierwsza["przebiegi"]]
    czasy2 = [p["t"] for p in druga["przebiegi"]]
    assert set(czasy1).isdisjoint(czasy2)
    assert czasy1[-1] > czasy2[0]

    koniec = duzy_klient.get("/api/automat/cron:a50?pomin=0&limit=50").json()
    assert len(koniec["przebiegi"]) == 30
    assert koniec["ma_wiecej"] is False
