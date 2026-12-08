"""Zrzut przełącznika komputerów i okna »Dodaj komputer« do docs/zrzuty/wiele-komputerow.png.

Uruchom z katalogu repozytorium: `.venv/bin/python -m skrypty.zrzut_wiele_komputerow`.
Dane są udawane: komputery i ich migawki leżą w tymczasowej bazie, a instalację w oknie
zastępuje gotowy postęp złożony z napisów `pulsator komputer dodaj` (bez SSH).
"""

import argparse
import base64
import json
import os
import platform
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.napisy.jezyk import JEZYKI
from pulsator.napisy.jezyk import ZMIENNA as ZMIENNA_JEZYKA
from pulsator.panel import utworz_aplikacje
from pulsator.system import SystemowePolecenia
from pulsator.wersja import ustal_wersje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.przegladarka import ADRES, automat, chwila, dodaj, udawany_stan
from tests.test_zdalne_api import wstaw_komputer


def _migawka() -> str:
    """Stan VPS: kopia, raport i jeden błąd w dzwonku."""
    kopia = automat(
        "kopia", "Kopie", "dziala", nazwa="Kopia bazy na serwer", kiedy="codziennie 03:00"
    )
    kopia["ostatni"] = {"t": chwila(-480), "wynik": "udany"}
    raport = automat("raport", "Raporty", "padlo", nazwa="Raport tygodniowy", kiedy="pn 07:00")
    raport["bledy_lista"] = [chwila(-35)]
    czyszczenie = automat("czysc", "Kopie", "dziala", nazwa="Czyszczenie starych kopii")
    stan = udawany_stan(kopia, raport, czyszczenie)
    stan["maszyna"] = "vps"
    return json.dumps(stan)


def _postep(n: dict[str, str], commit: str) -> list[str]:
    def w(klucz: str, **pola: str) -> str:
        tekst = n[klucz]
        for k, v in pola.items():
            tekst = tekst.replace("{" + k + "}", v)
        return tekst

    adres = "jan@192.0.2.10"
    return [
        w("komputer_krok_polaczenie", adres=adres),
        w("komputer_krok_system", system="Darwin arm64"),
        w("komputer_krok_uv_jest", sciezka="/Users/jan/.local/bin/uv"),
        w("komputer_krok_pakiet", commit=commit),
        w("komputer_krok_kopia", adres=adres),
        w("komputer_krok_instalacja"),
        w("komputer_krok_usluga"),
        w("komputer_krok_wersja"),
        w("komputer_krok_stan", commit=commit, ile="4"),
        w("komputer_dodany", nazwa="Mac w biurze", adres=adres),
    ]


def zrob_zrzut(cel: Path) -> None:
    cel.parent.mkdir(parents=True, exist_ok=True)
    commit = ustal_wersje(SystemowePolecenia()).commit or "?"
    platform.node = lambda: "laptop"  # nazwa komputera głównego na zrzucie, nie tego serwera
    with tempfile.TemporaryDirectory() as katalog:
        baza = Baza(Path(katalog) / "pulsator.sqlite")
        dodaj(baza, "poczta", "Poczta", ["udany", "udany"], nazwa="Poczta poranna")
        odczyt = (TERAZ - timedelta(seconds=40)).isoformat()
        wstaw_komputer(
            baza, "vps", "vps", commit=commit, ostatni_odczyt=odczyt, migawka_stanu=_migawka()
        )
        wstaw_komputer(
            baza, "mac", "jan@mac", system="Darwin", commit="1111111",
            ostatni_odczyt=odczyt, dodany="2026-12-07T09:00:00+00:00",
        )  # fmt: skip
        wstaw_komputer(
            baza, "serwer-domowy", "serwer", commit=commit,
            ostatni_odczyt="2026-12-06T10:42:00+00:00", dodany="2026-12-07T10:00:00+00:00",
            ostatni_blad="ssh: connect to host serwer port 22: Connection timed out",
        )  # fmt: skip
        aplikacja = utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep())
        klient = zaloguj(TestClient(aplikacja))
        praca = {"praca": "1", "linie": _postep(napisy(), commit), "koniec": True, "blad": None}
        praca["komputer"] = "Mac w biurze"

        def obsluz(route: Any) -> None:
            czesci = urlsplit(route.request.url)
            sciezka = czesci.path + (f"?{czesci.query}" if czesci.query else "")
            if czesci.path == "/api/komputery" and route.request.method == "POST":
                route.fulfill(status=202, content_type="application/json", body=json.dumps(praca))
                return
            if czesci.path.startswith("/api/komputery/praca/"):
                route.fulfill(content_type="application/json", body=json.dumps(praca))
                return
            odp = klient.request(
                route.request.method,
                sciezka,
                content=route.request.post_data_buffer,
                headers={"content-type": route.request.headers.get("content-type", "")},
            )
            ctype = odp.headers.get("content-type", "text/plain")
            route.fulfill(status=odp.status_code, content_type=ctype, body=odp.content)

        with sync_playwright() as pw:
            przegladarka = pw.chromium.launch()
            strona = przegladarka.new_page(viewport={"width": 1200, "height": 700})
            strona.route(f"{ADRES}/**", obsluz)
            strona.goto(f"{ADRES}/?komputer=vps")
            strona.wait_for_selector('.wiersz[data-id="kopia"]')
            strona.click("#przelacznik-komputerow")
            strona.wait_for_selector("#lista-komputerow .komputer-poz")
            strona.mouse.move(1150, 680)
            panel = strona.screenshot()

            strona.click("#dodaj-komputer")
            strona.fill("#adres-komputera", "jan@192.0.2.10")
            strona.fill("#nazwa-komputera", "Mac w biurze")
            wstaw_komputer(baza, "Mac w biurze", "jan@192.0.2.10", system="Darwin", commit=commit)
            strona.click("#komputer-start")
            strona.wait_for_selector("#postep-komputera li.gotowe")
            strona.wait_for_timeout(300)
            okno = strona.screenshot()
            obrazy = "".join(
                f'<img src="data:image/png;base64,{base64.b64encode(o).decode()}">'
                for o in (panel, okno)
            )
            zestaw = przegladarka.new_page(viewport={"width": 2408, "height": 700})
            zestaw.set_content(
                f'<body style="margin:0;display:flex;gap:8px;background:#cfd5de">{obrazy}</body>'
            )
            zestaw.screenshot(path=str(cel), full_page=True)
            przegladarka.close()
        baza.zamknij()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cel", type=Path, default=Path("docs/zrzuty/wiele-komputerow.png"))
    parser.add_argument(
        "--jezyk", choices=JEZYKI, default="en", help="język panelu na zrzucie (domyślnie en)"
    )
    argumenty = parser.parse_args()
    os.environ[ZMIENNA_JEZYKA] = argumenty.jezyk
    zrob_zrzut(argumenty.cel)


if __name__ == "__main__":
    main()
