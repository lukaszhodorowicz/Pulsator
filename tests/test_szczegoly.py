"""Testy GET /api/automat/{id}: dane szuflady szczegółów automatu (S7, S15, S20)."""

from datetime import timedelta
from typing import Any

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg, Wynik
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj


@pytest.fixture
def klient(baza: Baza) -> TestClient:
    return zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))
    )


def _automat(baza: Baza, **pola: Any) -> Automat:
    dane: dict[str, Any] = {
        "id": "a1",
        "maszyna": "m",
        "zrodlo": "cron",
        "nazwa": "Kopia",
        "polecenie": "restic backup ~",
        "harmonogram_slowami": "codziennie 03:00",
        "grupa": "Kopie",
    } | pola
    automat = Automat(**dane)
    baza.zapisz_automat(automat)
    return automat


def _przebieg(baza: Baza, godzin_temu: float, wynik: Wynik = "udany", **pola: Any) -> None:
    baza.dodaj_przebieg(
        Przebieg(automat_id="a1", start=TERAZ - timedelta(hours=godzin_temu), wynik=wynik, **pola)
    )


def test_nieznany_automat_daje_404(klient: TestClient) -> None:
    odp = klient.get("/api/automat/brak")
    assert odp.status_code == 404
    assert odp.json()["blad"]


def test_S7_dane_automatu(klient: TestClient, baza: Baza) -> None:
    _automat(baza)
    d = klient.get("/api/automat/a1").json()
    assert d["id"] == "a1"
    assert d["nazwa"] == "Kopia"
    assert d["grupa"] == "Kopie"
    assert d["kiedy"] == "codziennie 03:00"
    assert d["zrodlo"] == "cron"
    assert d["stan"] == "czeka"
    assert d["techniczne"]["polecenie"] == "restic backup ~"
    assert d["przebiegi"] == []
    assert d["koniec_wydruku"] is None
    assert d["opis"] == ""


def test_S7_pelny_opis_jednostki_w_szczegolach(klient: TestClient, baza: Baza) -> None:
    _automat(
        baza,
        zrodlo="systemd",
        nazwa="Odświeżanie indeksu",
        opis="Odświeżanie indeksu: co 5 min (D-1)",
    )
    assert klient.get("/api/automat/a1").json()["opis"] == "Odświeżanie indeksu: co 5 min (D-1)"


def test_S7_trzydziesci_ostatnich_przebiegow_od_najnowszego(klient: TestClient, baza: Baza) -> None:
    _automat(baza)
    for i in range(40):
        _przebieg(baza, godzin_temu=40 - i, czas_s=float(i))
    przebiegi = klient.get("/api/automat/a1").json()["przebiegi"]
    assert len(przebiegi) == 30
    assert przebiegi[0]["czas_s"] == 39.0
    assert przebiegi[-1]["czas_s"] == 10.0
    assert przebiegi[0]["t"] == (TERAZ - timedelta(hours=1)).isoformat()


def test_S7_przebieg_ma_wynik_czas_i_powod(klient: TestClient, baza: Baza) -> None:
    _automat(baza)
    _przebieg(baza, 1, "blad", kod=1, czas_s=12.5, powod="brak potwierdzenia wyniku")
    p = klient.get("/api/automat/a1").json()["przebiegi"][0]
    assert p["wynik"] == "blad"
    assert p["czas_s"] == 12.5
    assert p["powod"] == "brak potwierdzenia wyniku"
    assert p["kod"] == 1


def test_S7_koniec_wydruku_ostatniego_przebiegu(klient: TestClient, baza: Baza) -> None:
    _automat(baza)
    _przebieg(baza, 2, koniec_wydruku="starszy wydruk")
    _przebieg(baza, 1, koniec_wydruku="linia 1\nudany")
    assert klient.get("/api/automat/a1").json()["koniec_wydruku"] == "linia 1\nudany"


def test_S7_liczby_z_siedmiu_dni(klient: TestClient, baza: Baza) -> None:
    _automat(baza)
    _przebieg(baza, 24 * 8, "blad", czas_s=100.0)
    _przebieg(baza, 5, "udany", czas_s=10.0)
    _przebieg(baza, 4, "udany", czas_s=20.0)
    _przebieg(baza, 3, "zablokowany", czas_s=30.0)
    _przebieg(baza, 2, "ruszyl")
    liczby = klient.get("/api/automat/a1").json()["liczby7"]
    assert liczby["razem"] == 4
    assert liczby["udane"] == 2
    assert liczby["bledy"] == 1
    assert liczby["procent"] == pytest.approx(200 / 3)
    assert liczby["sredni_s"] == pytest.approx(20.0)


def test_S7_pominiety_nie_obniza_procentu_ani_nie_liczy_sie_do_bledow(
    klient: TestClient, baza: Baza
) -> None:
    """S7: automat z udanym, pominiętym i udanym przebiegiem ma 100%, 0 błędów i stan »działa«."""
    _automat(baza)
    _przebieg(baza, 3, "udany", czas_s=10.0)
    _przebieg(baza, 2, "pominiety", czas_s=0.0, powod="pominięty, poprzedni trwa")
    _przebieg(baza, 1, "udany", czas_s=20.0)
    d = klient.get("/api/automat/a1").json()
    assert d["stan"] == "dziala"
    assert d["liczby7"]["udane"] == 2
    assert d["liczby7"]["bledy"] == 0
    assert d["liczby7"]["procent"] == pytest.approx(100.0)
    assert d["liczby7"]["sredni_s"] == pytest.approx(15.0)
    assert [p["wynik"] for p in d["przebiegi"]] == ["udany", "pominiety", "udany"]


def test_liczby_bez_znanego_wyniku_nie_maja_procentu(klient: TestClient, baza: Baza) -> None:
    _automat(baza)
    _przebieg(baza, 1, "ruszyl")
    liczby = klient.get("/api/automat/a1").json()["liczby7"]
    assert liczby["procent"] is None
    assert liczby["sredni_s"] is None


def test_S15_sledz_wynik_tylko_przy_nieslezonym_cronie(klient: TestClient, baza: Baza) -> None:
    _automat(baza, id="c1", zrodlo="cron")
    _automat(baza, id="c2", zrodlo="cron", sledzony=True)
    _automat(baza, id="s1", zrodlo="systemd")
    _automat(baza, id="p1", zrodlo="pulsator", sledzony=True)
    assert klient.get("/api/automat/c1").json()["przyciski"]["sledz"] is True
    assert klient.get("/api/automat/c2").json()["przyciski"]["sledz"] is False
    assert klient.get("/api/automat/s1").json()["przyciski"]["sledz"] is False
    assert klient.get("/api/automat/p1").json()["przyciski"]["sledz"] is False


def test_S16_przestan_sledzic_tylko_przy_sledzonym_cronie(klient: TestClient, baza: Baza) -> None:
    """S16: szczegóły śledzonego automatu crona mają przestań-śledzić, a nie śledź."""
    _automat(baza, id="c1", zrodlo="cron")
    _automat(baza, id="c2", zrodlo="cron", sledzony=True)
    _automat(baza, id="s1", zrodlo="systemd")
    _automat(baza, id="p1", zrodlo="pulsator", sledzony=True)
    p_c1 = klient.get("/api/automat/c1").json()["przyciski"]
    p_c2 = klient.get("/api/automat/c2").json()["przyciski"]
    p_s1 = klient.get("/api/automat/s1").json()["przyciski"]
    p_p1 = klient.get("/api/automat/p1").json()["przyciski"]
    assert (p_c1["sledz"], p_c1["przestan_sledzic"]) == (True, False)
    assert (p_c2["sledz"], p_c2["przestan_sledzic"]) == (False, True)
    assert (p_s1["sledz"], p_s1["przestan_sledzic"]) == (False, False)
    assert (p_p1["sledz"], p_p1["przestan_sledzic"]) == (False, False)


def test_wstrzymaj_albo_wznow(klient: TestClient, baza: Baza) -> None:
    _automat(baza, id="a1")
    _automat(baza, id="a2", wstrzymany=True)
    p1 = klient.get("/api/automat/a1").json()["przyciski"]
    p2 = klient.get("/api/automat/a2").json()["przyciski"]
    assert (p1["wstrzymaj"], p1["wznow"], p1["uruchom"]) == (True, False, True)
    assert (p2["wstrzymaj"], p2["wznow"]) == (False, True)


def test_S20_zmien_poziom_zgody_tylko_przy_automatach_pulsatora(
    klient: TestClient, baza: Baza
) -> None:
    _automat(baza, id="p1", zrodlo="pulsator", skill="poczta", poziom_zgody="dontAsk")
    _automat(baza, id="c1", zrodlo="cron")
    p1 = klient.get("/api/automat/p1").json()
    assert p1["przyciski"]["poziom_zgody"] is True
    assert p1["poziom_zgody"] == "dontAsk"
    assert p1["skill"] == "poczta"
    assert klient.get("/api/automat/c1").json()["przyciski"]["poziom_zgody"] is False


def test_S20_zablokowany_przebieg_wyroznia_zmiane_zgody(klient: TestClient, baza: Baza) -> None:
    _automat(baza, zrodlo="pulsator", skill="poczta")
    _przebieg(baza, 2, "udany")
    _przebieg(baza, 1, "zablokowany", powod="brak zgody na Bash")
    d = klient.get("/api/automat/a1").json()
    assert d["przyciski"]["zgoda_wyrozniona"] is True
    assert d["przebiegi"][0]["powod"] == "brak zgody na Bash"


def test_S20_bez_blokady_zmiana_zgody_nie_jest_wyrozniona(klient: TestClient, baza: Baza) -> None:
    _automat(baza, zrodlo="pulsator", skill="poczta")
    _przebieg(baza, 2, "zablokowany", powod="brak zgody na Bash")
    _przebieg(baza, 1, "udany")
    assert klient.get("/api/automat/a1").json()["przyciski"]["zgoda_wyrozniona"] is False


def test_schowany_automat_tez_ma_szczegoly(klient: TestClient, baza: Baza) -> None:
    _automat(baza, schowany=True)
    assert klient.get("/api/automat/a1").json()["schowany"] is True


def test_odczyt_szczegolow_nie_zmienia_bazy(klient: TestClient, baza: Baza) -> None:
    automat = _automat(baza)
    klient.get("/api/automat/a1")
    assert baza.automaty() == [automat]
