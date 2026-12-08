"""Testy wydajności i odświeżania panelu w przeglądarce na bazie 60 automatów (S6, S7)."""

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from pulsator.baza import Baza
from pulsator.panel import utworz_aplikacje
from pulsator.system import UdawanePolecenia
from pulsator.zegar import StalyZegar
from tests.conftest import HASLO, TERAZ, nowy_dostep
from tests.przegladarka import Otworz, dodaj
from tests.test_wydajnosc import wypelnij_duza_baze


@pytest.fixture(scope="module")
def serwer_duzy(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Prawdziwy serwer uvicorn z 60 automatami, w tym jednym co minutę przez 30 dni."""
    sciezka: Path = tmp_path_factory.mktemp("duzy_serwer") / "pulsator.sqlite"
    baza = Baza(sciezka)
    wypelnij_duza_baze(baza)
    gniazdo = socket.socket()
    gniazdo.bind(("127.0.0.1", 0))
    port = gniazdo.getsockname()[1]
    gniazdo.close()

    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        zrodla=lambda: {},
        dostep=nowy_dostep(),
        polecenia=UdawanePolecenia(),  # serwer żyje dłużej niż blokada poleceń jednego testu
    )
    serwer = uvicorn.Server(
        uvicorn.Config(aplikacja, host="127.0.0.1", port=port, log_level="error")
    )
    watek = threading.Thread(target=serwer.run, daemon=True)
    watek.start()
    while not serwer.started:
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        serwer.should_exit = True
        watek.join(timeout=5)
        baza.zamknij()


def _otworz_zalogowany(przegladarka: Any, adres: str) -> Any:
    strona = przegladarka.new_page(viewport={"width": 1400, "height": 1000})
    strona.goto(f"{adres}/logowanie")
    strona.fill('input[name="haslo"]', HASLO)
    strona.click('button[type="submit"]')
    strona.wait_for_selector("#kafle .kafel")
    return strona


def test_S7_klik_w_automat_co_minute_otwiera_szczegoly_ponizej_0_4_s(
    przegladarka: Any, serwer_duzy: str
) -> None:
    """S7: od kliknięcia automatu co minutę (43 200 przebiegów) do widocznych szczegółów < 0,4 s."""
    strona = _otworz_zalogowany(przegladarka, serwer_duzy)
    try:
        start = time.perf_counter()
        strona.click('.wiersz[data-id="cron:notatki"] .nazwa-a')
        strona.wait_for_selector("#szuflada.otwarta h3")
        czas_s = time.perf_counter() - start
        assert czas_s < 0.4, f"Otwarcie szczegółów trwało {czas_s:.3f} s (limit 0,4 s)"
        assert "notatki" in strona.inner_text("#szuflada h3")
        assert strona.locator("#szuflada .lista-p li").count() == 30
        assert strona.locator("#szuflada .wykres rect").count() == 30
    finally:
        strona.close()


def test_S7_pokaz_wiecej_doladowuje_starsze_przebiegi(przegladarka: Any, serwer_duzy: str) -> None:
    """S7: przycisk »Pokaż więcej« dopisuje kolejną porcję przebiegów bez zmiany wykresu."""
    strona = _otworz_zalogowany(przegladarka, serwer_duzy)
    try:
        strona.click('.wiersz[data-id="cron:notatki"] .nazwa-a')
        strona.wait_for_selector("#szuflada.otwarta [data-wiecej]")
        assert strona.locator("#szuflada .lista-p li").count() == 30
        strona.click("#szuflada [data-wiecej]")
        strona.wait_for_function(
            "() => document.querySelectorAll('#szuflada .lista-p li').length === 80"
        )
        assert strona.locator("#szuflada .wykres rect").count() == 30
    finally:
        strona.close()


def test_S6_S7_odswiezanie_w_tle_nie_blokuje_klikniecia(
    przegladarka: Any, serwer_duzy: str
) -> None:
    """S6, S7: wolne odświeżanie /api/stan w tle nie blokuje otwarcia szczegółów po kliknięciu."""
    strona = _otworz_zalogowany(przegladarka, serwer_duzy)
    try:
        # Opóźniamy samo pobranie /api/stan w przeglądarce i odpalamy odświeżanie w tle.
        strona.evaluate(
            """() => {
                const orig = window.fetch;
                window.__stanZakonczony = false;
                window.fetch = async (url, opts) => {
                    if (String(url).startsWith('/api/stan')) {
                        await new Promise(r => setTimeout(r, 600));
                        const odp = await orig(url, opts);
                        window.__stanZakonczony = true;
                        return odp;
                    }
                    return orig(url, opts);
                };
                odswiez();
            }"""
        )

        start = time.perf_counter()
        strona.click('.wiersz[data-id="cron:notatki"] .nazwa-a')
        strona.wait_for_selector("#szuflada.otwarta h3")
        czas_s = time.perf_counter() - start
        assert czas_s < 0.4, f"Klik podczas /api/stan trwał {czas_s:.3f} s (limit 0,4 s)"
        assert strona.evaluate("() => window.__stanZakonczony") is False
        strona.wait_for_function("() => window.__stanZakonczony === true")
        assert strona.locator("#szuflada.otwarta").count() == 1
    finally:
        strona.close()


def test_S6_S7_odswiezanie_co_30_s_nie_przebudowuje_otwartych_szczegolow(
    otworz: Otworz, baza_z_automatami: Baza
) -> None:
    """S6, S7: odświeżenie co 30 s podmienia panel bez przebudowy otwartej szuflady szczegółów."""
    strona = otworz(zegar=True)
    strona.click('.wiersz[data-id="a2"] .nazwa-a')
    strona.wait_for_selector("#szuflada.otwarta details")
    strona.click("#szuflada details summary")
    assert strona.locator("#szuflada details[open]").count() == 1
    strona.evaluate(
        "() => { document.querySelector('#szuflada h3').dataset.znacznik = 'ten-sam'; }"
    )

    dodaj(baza_z_automatami, "a5", "Poczta", ["blad"])
    strona.clock.run_for(31_000)
    strona.wait_for_function(
        "() => document.querySelector('[data-filtr=\"padlo\"] .licz').textContent === '2'"
    )

    assert strona.locator("#szuflada.otwarta").count() == 1
    assert strona.locator("#szuflada details[open]").count() == 1
    assert strona.get_attribute("#szuflada h3", "data-znacznik") == "ten-sam"
