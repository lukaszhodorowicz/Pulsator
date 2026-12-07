"""Testy grup od źródła przez zbieracz do /api/stan: słownik grup i wybór użytkownika (S21, S22)."""

import json
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zbieracz import Zrodla, zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron
from pulsator.zrodla.systemd import POLA_SHOW, ZrodloSystemd
from tests.conftest import TERAZ, nowy_dostep, zaloguj

DOM = "/home/jan/.config/systemd/user"
CRONTAB = """\
*/5 * * * * ~/bin/pobierz-poczte.sh
0 * * * * python3 ~/bin/bledy_synchronizacji.py
30 6 * * * ~/bin/raport-dzienny.sh
"""
TIMERY = [
    {"next": 1, "unit": "automat-poczta.timer", "activates": "automat-poczta.service"},
    {"next": 1, "unit": "przypomnij-laptop-ff51.timer",
     "activates": "przypomnij-laptop-ff51.service"},
]  # fmt: skip
PLIKI = [
    {"unit_file": "wymiana-plikow.service", "state": "enabled", "preset": None},
    {"unit_file": "demon-pulpitu.service", "state": "enabled", "preset": None},
]
GRUPA_CIAGLE = "Działają cały czas"
OCZEKIWANE = {
    "pobierz-poczte": "Poczta",
    "automat-poczta": "Poczta",
    "bledy_synchronizacji": "Synchronizacja",
    "przypomnij-laptop-ff51": "Przypomnienia",
    "wymiana-plikow": GRUPA_CIAGLE,
    "demon-pulpitu": GRUPA_CIAGLE,
    "raport-dzienny": "Inne",
}


def _ok(wyjscie: str) -> WynikPolecenia:
    return WynikPolecenia(0, wyjscie, "")


def _show(jednostka: str) -> tuple[str, ...]:
    return ("systemctl", "--user", "show", "--timestamp=unix", "-p", POLA_SHOW, jednostka)


def _udawany_system() -> UdawanePolecenia:
    wyniki: dict[tuple[str, ...], WynikPolecenia] = {
        ("crontab", "-l"): _ok(CRONTAB),
        ("systemctl", "--user", "list-timers", "--all", "-o", "json"): _ok(json.dumps(TIMERY)),
        ("systemctl", "--user", "list-unit-files", "--type=service", "--state=enabled",
         "-o", "json"): _ok(json.dumps(PLIKI)),
    }  # fmt: skip
    for nazwa in ("automat-poczta", "przypomnij-laptop-ff51", "wymiana-plikow", "demon-pulpitu"):
        for rodzaj in ("timer", "service"):
            wyniki[_show(f"{nazwa}.{rodzaj}")] = _ok(f"FragmentPath={DOM}/{nazwa}.{rodzaj}\n")
    return UdawanePolecenia(wyniki)


@pytest.fixture
def zrodla() -> Zrodla:
    polecenia = _udawany_system()
    zegar = StalyZegar(TERAZ)
    cron = ZrodloCron(
        polecenia, zegar, strefa=ZoneInfo("Europe/Warsaw"), maszyna="laptop", uzytkownik="jan"
    )
    return {"cron": cron, "systemd": ZrodloSystemd(polecenia, "laptop")}


@pytest.fixture
def klient(baza: Baza) -> TestClient:
    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        zrodla=lambda: {},
        polecenia=UdawanePolecenia(),
        dostep=nowy_dostep(),
    )
    return zaloguj(TestClient(aplikacja))


def _stan(klient: TestClient) -> dict[str, dict[str, Any]]:
    return {a["nazwa"]: a for a in klient.get("/api/stan").json()["automaty"]}


def test_zbieracz_przypisuje_grupe_ze_slownika_nowym_automatom_S21_S22(
    baza: Baza, zrodla: Zrodla, klient: TestClient
) -> None:
    """S21, S22: automaty z crona i systemd mają w /api/stan grupę ze słownika, reszta »Inne«."""
    zbierz(baza, zrodla, TERAZ)
    grupy = {nazwa: a["grupa"] for nazwa, a in _stan(klient).items()}
    assert grupy == OCZEKIWANE


def test_przeniesiony_automat_zostaje_w_swojej_grupie_po_obiegu_S21_S23(
    baza: Baza, zrodla: Zrodla, klient: TestClient
) -> None:
    """S21, S23: grupa z POST /api/automat/{id}/grupa (też ciągłego i »Inne«) przetrwa obiegi."""
    zbierz(baza, zrodla, TERAZ)
    stan = _stan(klient)
    poczta, syncthing = stan["automat-poczta"]["id"], stan["bledy_synchronizacji"]["id"]
    wymiana = stan["wymiana-plikow"]["id"]
    assert klient.post(f"/api/automat/{poczta}/grupa", json={"grupa": "Forum"}).status_code == 200
    assert klient.post(f"/api/automat/{syncthing}/grupa", json={"grupa": "Inne"}).status_code == 200
    odp = klient.post(f"/api/automat/{wymiana}/grupa", json={"grupa": "Wymiana"})
    assert odp.status_code == 200

    zbierz(baza, zrodla, TERAZ)
    zbierz(baza, zrodla, TERAZ)

    stan = _stan(klient)
    assert stan["automat-poczta"]["grupa"] == "Forum"
    assert stan["bledy_synchronizacji"]["grupa"] == "Inne"
    assert stan["wymiana-plikow"]["grupa"] == "Wymiana"
    assert stan["demon-pulpitu"]["grupa"] == napisy()["grupa_ciagle"]


def test_obieg_naprawia_inne_w_bazie_sprzed_poprawki_S21(
    baza: Baza, zrodla: Zrodla, klient: TestClient
) -> None:
    """S21: porowy zapisany z »Inne« dostaje grupę ze słownika, inny porowy zostaje."""
    for a in zrodla["systemd"].automaty() + zrodla["cron"].automaty():
        baza.zapisz_automat(a)
    baza.zapisz_automat(
        Automat(
            id="systemd:automat-poczta.service",
            maszyna="laptop",
            zrodlo="systemd",
            nazwa="automat-poczta",
            polecenie="",
            rodzaj="porowy",
            grupa="Kopie",
        )
    )
    assert {a["grupa"] for a in _stan(klient).values()} == {"Inne", "Kopie"}

    zbierz(baza, zrodla, TERAZ)

    grupy = {nazwa: a["grupa"] for nazwa, a in _stan(klient).items()}
    assert grupy == {**OCZEKIWANE, "automat-poczta": "Kopie"}


def test_obieg_migruje_istniejace_automaty_ciagle_do_dzialaja_caly_czas_S21_S23(
    baza: Baza, zrodla: Zrodla, klient: TestClient
) -> None:
    """S21, S23: automaty ciągłe z grupą automatyczną migrują przy obiegu; ręczne zostają."""
    for a in zrodla["systemd"].automaty() + zrodla["cron"].automaty():
        baza.zapisz_automat(a)
    baza.zapisz_automat(
        Automat(
            id="systemd:wymiana-plikow.service",
            maszyna="laptop",
            zrodlo="systemd",
            nazwa="wymiana-plikow",
            polecenie="",
            rodzaj="ciagly",
            grupa="Komentarze",
            grupa_uzytkownika=False,
        )
    )
    baza.zapisz_automat(
        Automat(
            id="systemd:demon-pulpitu.service",
            maszyna="laptop",
            zrodlo="systemd",
            nazwa="demon-pulpitu",
            polecenie="",
            rodzaj="ciagly",
            grupa="Inne",
            grupa_uzytkownika=False,
        )
    )

    raport = zbierz(baza, zrodla, TERAZ)

    grupa_ciagle = napisy()["grupa_ciagle"]
    assert raport.zmienione >= 2
    stan = _stan(klient)
    assert stan["wymiana-plikow"]["grupa"] == grupa_ciagle
    assert stan["demon-pulpitu"]["grupa"] == grupa_ciagle
    wymiana_db = baza.automat("systemd:wymiana-plikow.service")
    assert wymiana_db is not None and not wymiana_db.grupa_uzytkownika

    assert zbierz(baza, zrodla, TERAZ).zmienione == 0

    baza.ustaw_grupe("systemd:wymiana-plikow.service", "Komentarze")
    zbierz(baza, zrodla, TERAZ)
    assert _stan(klient)["wymiana-plikow"]["grupa"] == "Komentarze"
    assert _stan(klient)["demon-pulpitu"]["grupa"] == grupa_ciagle
