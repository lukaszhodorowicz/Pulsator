"""Zrzut panelu z każdą ikoną stanu do docs/zrzuty/ikony-stanow.png (do obejrzenia przez człowieka).

Uruchom z katalogu repozytorium: `.venv/bin/python -m skrypty.zrzut_ikon_stanow`.
"""

import argparse
import base64
import json
import os
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.napisy.jezyk import JEZYKI
from pulsator.napisy.jezyk import ZMIENNA as ZMIENNA_JEZYKA
from pulsator.opis_pory import przeloz_kiedy
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.przegladarka import ADRES, automat, chwila, dodaj, udawany_stan

STANY = ["dziala", "padlo", "spozniony", "bez_wyniku", "czeka", "chodzi", "stoi"]
WYNIKI = ["zablokowany", "pominiety", "ruszyl", "blad", "udany"]


def stan_zrzutu() -> dict[str, Any]:
    """Grupa z automatem w każdym stanie, jeden wstrzymany; błąd i spóźnienie w zdarzeniach.

    Opis pory idzie przez `przeloz_kiedy` jak w prawdziwym /api/stan, więc jest w języku zrzutu.
    """
    automaty = [automat(s, "Każdy stan", s, nazwa=f"stan: {s}") for s in STANY]
    automaty[1]["bledy_lista"] = [chwila(-10)]
    automaty[2]["ostatni"] = {"t": chwila(-90), "wynik": "udany"}
    automaty.append(automat("pauza", "Każdy stan", "dziala", nazwa="wstrzymany", wstrzymany=True))
    automaty[0]["nazwa"] = "stan: dziala (szczegóły obok)"
    return przeloz_kiedy(udawany_stan(*automaty))


def zrob_zrzut(cel: Path) -> None:
    cel.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as katalog:
        baza = Baza(Path(katalog) / "pulsator.sqlite")
        dodaj(baza, "dziala", "Każdy stan", WYNIKI, nazwa="stan: dziala")
        aplikacja = utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep())
        klient = zaloguj(TestClient(aplikacja))
        stan = json.dumps(stan_zrzutu())

        def obsluz(route: Any) -> None:
            czesci = urlsplit(route.request.url)
            sciezka = czesci.path + (f"?{czesci.query}" if czesci.query else "")
            if sciezka == "/api/stan":
                route.fulfill(content_type="application/json", body=stan)
                return
            odp = klient.request(
                route.request.method, sciezka, content=route.request.post_data_buffer
            )
            ctype = odp.headers.get("content-type", "text/plain")
            route.fulfill(status=odp.status_code, content_type=ctype, body=odp.content)

        with sync_playwright() as pw:
            przegladarka = pw.chromium.launch()
            strona = przegladarka.new_page(viewport={"width": 1400, "height": 830})
            strona.route(f"{ADRES}/**", obsluz)
            strona.goto(f"{ADRES}/")
            strona.wait_for_selector("#kafle .kafel")
            strona.click("#dzwonek")
            strona.mouse.move(700, 820)
            panel = strona.screenshot()
            strona.click("#dzwonek")
            strona.click('.wiersz[data-id="dziala"] .nazwa-a')
            strona.wait_for_selector("#szuflada.otwarta")
            strona.wait_for_timeout(400)
            szuflada = strona.locator("#szuflada").screenshot()
            obrazy = "".join(
                f'<img src="data:image/png;base64,{base64.b64encode(o).decode()}">'
                for o in (panel, szuflada)
            )
            zestaw = przegladarka.new_page(viewport={"width": 1900, "height": 830})
            zestaw.set_content(
                f'<body style="margin:0;display:flex;gap:8px;align-items:flex-start;'
                f'background:#cfd5de">{obrazy}</body>'
            )
            zestaw.screenshot(path=str(cel), full_page=True)
            przegladarka.close()
        baza.zamknij()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cel", type=Path, default=Path("docs/zrzuty/ikony-stanow.png"))
    parser.add_argument(
        "--jezyk", choices=JEZYKI, default="en", help="język panelu na zrzucie (domyślnie en)"
    )
    argumenty = parser.parse_args()
    os.environ[ZMIENNA_JEZYKA] = argumenty.jezyk
    zrob_zrzut(argumenty.cel)


if __name__ == "__main__":
    main()
