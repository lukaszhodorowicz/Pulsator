"""Wspólne przygotowanie testów: baza w katalogu tymczasowym, stały zegar i logowanie do panelu."""

from collections.abc import Iterator
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.dostep import Dostep, skrot_hasla
from pulsator.zegar import StalyZegar

TERAZ = datetime(2026, 12, 6, 11, 0, tzinfo=UTC)
HASLO = "dobre-haslo-123"
KLUCZ = bytes(range(32))


@cache
def _skrot() -> str:
    return skrot_hasla(HASLO)


def nowy_dostep(zegar: StalyZegar | None = None) -> Dostep:
    """Dostęp z hasłem HASLO; skrót liczony raz na całe testy."""
    return Dostep(skrot=_skrot(), klucz=KLUCZ, zegar=zegar or StalyZegar(TERAZ))


@pytest.fixture
def dostep() -> Dostep:
    return nowy_dostep()


def zaloguj(klient: TestClient, haslo: str = HASLO) -> TestClient:
    """Loguje klienta i ustawia nagłówek CSRF dla kolejnych POST."""
    odp = klient.post("/logowanie", data={"haslo": haslo}, follow_redirects=False)
    assert odp.status_code == 303, odp.text
    klient.headers["X-CSRF-Token"] = klient.cookies["pulsator_csrf"]
    return klient


@pytest.fixture
def baza(tmp_path: Path) -> Iterator[Baza]:
    b = Baza(tmp_path / "pulsator.sqlite")
    yield b
    b.zamknij()


from tests.przegladarka import baza_z_automatami, otworz, przegladarka  # noqa: E402, F401
