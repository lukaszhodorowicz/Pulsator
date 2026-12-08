"""Zrzut i nagranie panelu z trwającymi automatami do docs/zrzuty/ (trwa-teraz.png i .webm).

Uruchom z katalogu repozytorium: `.venv/bin/python -m skrypty.zrzut_trwa_teraz`.
"""

import argparse
import os
import shutil
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Przebieg
from pulsator.napisy.jezyk import JEZYKI
from pulsator.napisy.jezyk import ZMIENNA as ZMIENNA_JEZYKA
from pulsator.panel import utworz_aplikacje
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.przegladarka import ADRES, dodaj

ROZMIAR = {"width": 1400, "height": 760}


class ZegarNagrania:
    """Zegar panelu, który idzie od chwili TERAZ, żeby liczniki na nagraniu rosły."""

    def __init__(self) -> None:
        self._start = time.monotonic()

    def teraz(self) -> datetime:
        return TERAZ + timedelta(seconds=time.monotonic() - self._start)


def _w_toku(baza: Baza, ident: str, sekund_temu: int) -> tuple[int, Przebieg]:
    przebieg = Przebieg(ident, TERAZ - timedelta(seconds=sekund_temu), "ruszyl")
    numer = baza.zacznij_przebieg(przebieg, TERAZ - timedelta(hours=1))
    assert numer is not None
    return numer, przebieg


def _wypelnij(baza: Baza) -> tuple[int, Przebieg]:
    """Dwa trwające automaty (skrypt i sesja agenta), jeden czekający i kilka zwykłych."""
    udane = ["udany"] * 12
    dodaj(baza, "indeks", "Pamięć", udane, nazwa="indeks_notatek", sledzony=True)
    dodaj(baza, "kopia", "Pamięć", [*udane, "blad"], nazwa="kopia-notatek", sledzony=True)
    dodaj(baza, "nowy", "Pamięć", [], nazwa="porządki-w-pamięci", skill="porzadki")
    dodaj(baza, "staty", "Raporty", udane, nazwa="statystyki-sklepu", skill="statystyki")
    dodaj(baza, "poczta", "Raporty", udane, nazwa="poczta-poranna")
    _w_toku(baza, "staty", 105)
    return _w_toku(baza, "indeks", 12)


def nagraj(zrzut: Path, nagranie: Path) -> None:
    for plik in (zrzut, nagranie):
        plik.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as katalog:
        baza = Baza(Path(katalog) / "pulsator.sqlite")
        numer, przebieg = _wypelnij(baza)
        zegar = ZegarNagrania()
        klient = zaloguj(TestClient(utworz_aplikacje(baza=baza, zegar=zegar, dostep=nowy_dostep())))

        def obsluz(route: Any) -> None:
            czesci = urlsplit(route.request.url)
            sciezka = czesci.path + (f"?{czesci.query}" if czesci.query else "")
            odp = klient.request(
                route.request.method, sciezka, content=route.request.post_data_buffer
            )
            ctype = odp.headers.get("content-type", "text/plain")
            route.fulfill(status=odp.status_code, content_type=ctype, body=odp.content)

        with sync_playwright() as pw:
            przegladarka = pw.chromium.launch()
            kontekst = przegladarka.new_context(
                viewport=ROZMIAR,  # type: ignore[arg-type]
                record_video_dir=katalog,
                record_video_size={"width": 1120, "height": 608},
            )
            strona = kontekst.new_page()
            strona.route(f"{ADRES}/**", obsluz)
            strona.goto(f"{ADRES}/")
            strona.wait_for_selector("#pasek-trwa:not([hidden])")
            strona.wait_for_timeout(1500)
            strona.screenshot(path=str(zrzut))
            strona.wait_for_timeout(6000)
            koniec = zegar.teraz()
            czas_s = (koniec - przebieg.start).total_seconds()
            baza.zakoncz_przebieg(
                numer, Przebieg("indeks", przebieg.start, "udany", koniec=koniec, czas_s=czas_s)
            )
            strona.wait_for_selector('.wiersz[data-id="indeks"]:not(.trwa)')
            strona.wait_for_timeout(4000)
            film = strona.video
            kontekst.close()
            if film is not None:
                shutil.move(str(film.path()), nagranie)
            przegladarka.close()
        baza.zamknij()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zrzut", type=Path, default=Path("docs/zrzuty/trwa-teraz.png"))
    parser.add_argument("--nagranie", type=Path, default=Path("docs/zrzuty/trwa-teraz.webm"))
    parser.add_argument(
        "--jezyk", choices=JEZYKI, default="en", help="język panelu na zrzucie (domyślnie en)"
    )
    argumenty = parser.parse_args()
    os.environ[ZMIENNA_JEZYKA] = argumenty.jezyk
    nagraj(argumenty.zrzut, argumenty.nagranie)


if __name__ == "__main__":
    main()
