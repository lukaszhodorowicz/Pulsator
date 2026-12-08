"""Wspólne przygotowanie testów: baza w katalogu tymczasowym, stały zegar i logowanie do panelu."""

from collections.abc import Iterator
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.dostep import Dostep, skrot_hasla
from pulsator.system import SystemowePolecenia
from pulsator.wersja import Wersja
from pulsator.zegar import StalyZegar
from tests.straznik_systemu import Straznik, usun_straznika, zaloz_straznika

TERAZ = datetime(2026, 12, 6, 11, 0, tzinfo=UTC)
HASLO = "dobre-haslo-123"
KLUCZ = bytes(range(32))
TESTOWA_WERSJA = Wersja(
    numer="0.1.0",
    commit="936404c",
    data="2026-12-06T18:32:40+00:00",
    adres="https://github.com/lukaszhodorowicz/Pulsator/commit/936404c0123456789",
)


_STRAZNIK: list[Straznik] = []


def pytest_configure(config: pytest.Config) -> None:
    """Przed pierwszym testem: tymczasowy HOME i atrapy systemctl, crontab, ssh itd. w PATH."""
    _STRAZNIK.append(zaloz_straznika())


def straznik() -> Straznik:
    return _STRAZNIK[0]


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Zabronione wywołanie prawdziwego polecenia systemu w trakcie testów oblewa cały przebieg."""
    if _STRAZNIK and straznik().wywolania():
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    wywolania = straznik().wywolania() if _STRAZNIK else []
    if wywolania:
        terminalreporter.section("strażnik systemu: testy wołały prawdziwe polecenia", red=True)
        for wiersz in wywolania:
            terminalreporter.write_line(wiersz)


def pytest_unconfigure(config: pytest.Config) -> None:
    if _STRAZNIK:
        usun_straznika(_STRAZNIK.pop())


@cache
def _skrot() -> str:
    return skrot_hasla(HASLO)


def nowy_dostep(zegar: StalyZegar | None = None) -> Dostep:
    """Dostęp z hasłem HASLO; skrót liczony raz na całe testy."""
    return Dostep(skrot=_skrot(), klucz=KLUCZ, zegar=zegar or StalyZegar(TERAZ))


@pytest.fixture(autouse=True)
def bez_prawdziwych_polecen(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zasada 3: testy nie wołają prawdziwych poleceń (np. `crontab -` użytkownika).

    Wyjątek: testy samej warstwy systemu, które podstawiają subprocess.Popen.
    """
    # Testy sprawdzają polskie napisy, chyba że test sam ustawi język (PULSATOR_LANG albo plik).
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    # Panel i `pulsator --version` dostają stałą wersję zamiast pytać prawdziwego gita.
    for modul in ("pulsator.panel", "pulsator.cli"):
        monkeypatch.setattr(f"{modul}.ustal_wersje", lambda *_a, **_k: TESTOWA_WERSJA)
    if request.module.__name__ == "tests.test_system":
        return

    def blokada(_self: object, polecenie: list[str], *_a: object, **_k: object) -> None:
        raise AssertionError(f"test woła prawdziwe polecenie {polecenie}; użyj UdawanePolecenia")

    monkeypatch.setattr(SystemowePolecenia, "uruchom", blokada)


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


from tests.przegladarka import (  # noqa: E402, F401
    baza_z_automatami,
    kazda_przegladarka,
    otworz,
    przegladarka,
    uruchom_silnik,
)
from tests.udawany_ssh import udawany_ssh  # noqa: E402, F401
