"""Testy rozpoznania strefy czasowej komputera i jej obecności w /api/stan oraz szczegółach."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator import strefa
from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.panel import utworz_aplikacje
from pulsator.strefa import strefa_komputera
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj

BRAK = Path("/nie/ma/takiego/pliku")


def test_strefa_z_dowiazania_localtime(tmp_path: Path) -> None:
    """Dowiązanie /etc/localtime (Linux i Mac) wskazuje plik strefy w katalogu zoneinfo."""
    for cel in ("/usr/share/zoneinfo/Europe/Warsaw", "/var/db/timezone/zoneinfo/Europe/Warsaw"):
        link = tmp_path / "localtime"
        link.unlink(missing_ok=True)
        link.symlink_to(cel)
        assert strefa_komputera(TERAZ, {}, link, BRAK) == "Europe/Warsaw"


def test_strefa_ze_zmiennej_tz_ma_pierwszenstwo(tmp_path: Path) -> None:
    link = tmp_path / "localtime"
    link.symlink_to("/usr/share/zoneinfo/Etc/UTC")
    assert strefa_komputera(TERAZ, {"TZ": ":Europe/Warsaw"}, link, BRAK) == "Europe/Warsaw"
    assert strefa_komputera(TERAZ, {"TZ": "Nie/Ma"}, link, BRAK) == "Etc/UTC"


def test_strefa_z_pliku_timezone(tmp_path: Path) -> None:
    plik = tmp_path / "timezone"
    plik.write_text("Europe/Warsaw\n", encoding="utf-8")
    assert strefa_komputera(TERAZ, {}, BRAK, plik) == "Europe/Warsaw"


@pytest.mark.parametrize(
    ("przesuniecie", "nazwa"),
    [(0, "Etc/GMT"), (1, "Etc/GMT-1"), (-5, "Etc/GMT+5"), (5.5, "+05:30")],
)
def test_strefa_z_przesuniecia_gdy_brak_nazwy(przesuniecie: float, nazwa: str) -> None:
    """Bez nazwy strefy (np. Windows) zostaje przesunięcie czasu komputera."""
    chwila = TERAZ.astimezone(timezone(timedelta(hours=przesuniecie)))
    assert strefa_komputera(chwila, {}, BRAK, BRAK, lokalnie=lambda t: t) == nazwa


def test_api_stan_i_szczegoly_podaja_strefe_komputera(
    baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/api/stan i /api/automat/{id} niosą nazwę strefy komputera, w której liczą się pory."""
    monkeypatch.setattr(strefa, "strefa_komputera", lambda teraz: "Europe/Warsaw")
    baza.zapisz_automat(Automat(id="a", maszyna="m", zrodlo="cron", nazwa="n", polecenie="x"))
    klient = zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))
    )
    assert klient.get("/api/stan").json()["strefa"] == "Europe/Warsaw"
    assert klient.get("/api/automat/a").json()["strefa"] == "Europe/Warsaw"


def test_strefa_tego_komputera_to_nazwa() -> None:
    assert strefa_komputera(datetime(2026, 1, 1, tzinfo=UTC))
