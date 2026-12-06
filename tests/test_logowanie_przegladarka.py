"""Test w przeglądarce (S33): niezalogowany widzi tylko okno logowania, po haśle widzi panel."""

from typing import Any
from urllib.parse import urlsplit

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import HASLO, TERAZ, nowy_dostep
from tests.przegladarka import ADRES, dodaj


def _strona_przez_klienta(przegladarka: Any, klient: TestClient) -> Any:
    """Strona, której żądania obsługuje aplikacja.

    Playwright nie przechodzi przekierowań z route.fulfill, więc przekierowania i ciasteczka
    sesji obsługuje klient testowy, jak zrobiłaby to przeglądarka.
    """
    strona = przegladarka.new_page()

    def obsluz(route: Any) -> None:
        zap = route.request
        czesci = urlsplit(zap.url)
        sciezka = czesci.path + (f"?{czesci.query}" if czesci.query else "")
        odp = klient.request(
            zap.method,
            sciezka,
            content=zap.post_data_buffer,
            headers={
                "content-type": zap.headers.get("content-type", ""),
                "x-csrf-token": zap.headers.get("x-csrf-token", ""),
            },
        )
        route.fulfill(
            status=odp.status_code,
            content_type=odp.headers.get("content-type", "text/plain"),
            body=odp.content,
        )

    strona.route(f"{ADRES}/**", obsluz)
    return strona


def test_S33_niezalogowany_widzi_okno_logowania_a_po_hasle_panel(
    przegladarka: Any, baza: Baza
) -> None:
    dodaj(baza, "a1", "Kopie", ["udany"])
    aplikacja = utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep())
    klient = TestClient(aplikacja, base_url=ADRES)
    strona = _strona_przez_klienta(przegladarka, klient)
    try:
        strona.goto(f"{ADRES}/")
        assert strona.locator("#haslo").is_visible()
        assert strona.locator("#kafle").count() == 0
        assert "Automat a1" not in strona.content()

        strona.fill("#haslo", "zle-haslo")
        strona.click("button[type=submit]")
        strona.wait_for_selector("text=Złe hasło")
        assert strona.locator("#kafle").count() == 0

        strona.fill("#haslo", HASLO)
        strona.click("button[type=submit]")
        strona.wait_for_selector("#kafle .kafel")
        assert "Automat a1" in strona.content()

        # Panel dokleja token CSRF z ciasteczka do każdego POST, więc akcje działają.
        token = klient.cookies["pulsator_csrf"]
        kod = strona.evaluate(
            """async (token) => {
              document.cookie = 'pulsator_csrf=' + token + '; path=/';
              const odp = await fetch('/api/automat/a1/schowaj', { method: 'POST' });
              return odp.status;
            }""",
            token,
        )
        assert kod == 200
        automat = baza.automat("a1")
        assert automat is not None and automat.schowany
    finally:
        strona.close()
