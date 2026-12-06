"""Wspólne dla testów panelu w przeglądarce: Chromium z Playwright, otwieranie panelu, dane."""

import json
import shutil
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj

ADRES = "http://pulsator.test"
Strona = Any
Otworz = Callable[..., Strona]


def _kandydaci_przegladarki() -> list[dict[str, Any]]:
    """Kolejność uruchamiania Chromium: wbudowane Playwrighta, kanały i binaria systemowe."""
    kandydaci: list[dict[str, Any]] = [{}, {"channel": "chrome"}, {"channel": "msedge"}]
    widziane: set[str] = set()
    for nazwa in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        sciezka = shutil.which(nazwa)
        if sciezka and sciezka not in widziane:
            widziane.add(sciezka)
            kandydaci.append({"executable_path": sciezka})
    return kandydaci


@pytest.fixture(scope="session")
def przegladarka() -> Iterator[Any]:
    """Chromium z Playwright (wbudowane albo systemowe Chrome/Chromium/Edge)."""
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as pw:
        ostatni_blad: Exception | None = None
        uruchomiona: Any = None
        for opcje in _kandydaci_przegladarki():
            try:
                uruchomiona = pw.chromium.launch(**opcje)
                break
            except Error as blad:
                ostatni_blad = blad
        if uruchomiona is None:
            raise RuntimeError(f"Brak przeglądarki Chromium/Chrome dla Playwright: {ostatni_blad}")
        yield uruchomiona
        uruchomiona.close()


@pytest.fixture
def otworz(przegladarka: Any, baza: Baza) -> Iterator[Otworz]:
    """Otwiera panel; zapytania idą do aplikacji w TestClient, stan może być podmieniony."""
    klient = zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))
    )
    strony: list[Any] = []

    def _otworz(
        stan: dict[str, Any] | None = None,
        zegar: bool = False,
        strefa_przegladarki: str | None = None,
    ) -> Strona:
        strona = przegladarka.new_page(
            viewport={"width": 1400, "height": 1000}, timezone_id=strefa_przegladarki
        )
        strona.licznik_stanu = 0

        def obsluz(route: Any) -> None:
            zap = route.request
            czesci = urlsplit(zap.url)
            sciezka = czesci.path + (f"?{czesci.query}" if czesci.query else "")
            if sciezka == "/api/stan":
                strona.licznik_stanu += 1
                if stan is not None:
                    route.fulfill(content_type="application/json", body=json.dumps(stan))
                    return
            odp = klient.request(
                zap.method,
                sciezka,
                content=zap.post_data_buffer,
                headers={"content-type": zap.headers.get("content-type", "")},
            )
            route.fulfill(
                status=odp.status_code,
                content_type=odp.headers.get("content-type", "text/plain"),
                body=odp.content,
            )

        strona.route(f"{ADRES}/**", obsluz)
        if zegar:
            strona.clock.install()
        strona.goto(f"{ADRES}/")
        strona.wait_for_selector("#kafle .kafel")
        strony.append(strona)
        return strona

    yield _otworz
    for s in strony:
        s.close()


def dodaj(baza: Baza, ident: str, grupa: str, wyniki: list[str], **pola: Any) -> None:
    dane: dict[str, Any] = {"nazwa": f"Automat {ident}"} | pola
    baza.zapisz_automat(
        Automat(
            id=ident,
            maszyna="m",
            zrodlo="cron",
            polecenie="x",
            grupa=grupa,
            **dane,
        )
    )
    for i, w in enumerate(wyniki):
        start = TERAZ - timedelta(minutes=15 * (len(wyniki) - i))
        baza.dodaj_przebieg(Przebieg(automat_id=ident, start=start, wynik=w, czas_s=2.0))  # type: ignore[arg-type]


def automat(ident: str, grupa: str, stan: str, **pola: Any) -> dict[str, Any]:
    """Automat w kształcie /api/stan do udawanego stanu."""
    a: dict[str, Any] = {
        "id": ident,
        "nazwa": f"Automat {ident}",
        "grupa": grupa,
        "kiedy": "co 15 min",
        "skill": False,
        "zrodlo": "cron",
        "stan": stan,
        "ostatni": None,
        "nastepny": None,
        "ok7": 0,
        "bledy7": 0,
        "razem7": 0,
        "sredni_s": None,
        "seria": [],
        "os": [],
        "przyszle": [],
        "bledy_lista": [],
        "techniczne": "x",
        "opis_systemu": None,
        "wzor": None,
        "poziom_zgody": "auto",
        "rodzaj": "porowy",
    }
    a.update(pola)
    return a


def udawany_stan(*automaty: dict[str, Any]) -> dict[str, Any]:
    return {
        "teraz": TERAZ.isoformat(),
        "strefa": "Etc/UTC",
        "maszyna": "laptop",
        "system": "Linux",
        "automaty": list(automaty),
        "skille": [],
        "kubel_min": 15,
        "wstecz": 96,
        "naprzod": 48,
    }


def chwila(minuty: float) -> str:
    return (TERAZ + timedelta(minutes=minuty)).isoformat()


def kafle(strona: Strona) -> list[str]:
    """Liczby z kafli: działa, padło, spóźnione, bez wyniku."""
    kafle = ["dziala", "padlo", "spozniony", "bez_wyniku"]
    return [strona.inner_text(f'[data-filtr="{k}"] .licz') for k in kafle]


def widoczne_wiersze(strona: Strona) -> list[str]:
    return strona.eval_on_selector_all(".wiersz", "w => w.map(x => x.dataset.id)")


@pytest.fixture
def baza_z_automatami(baza: Baza) -> Baza:
    dodaj(baza, "a1", "Poczta", ["udany", "udany"])
    dodaj(baza, "a2", "Forum", ["udany", "blad"])
    dodaj(baza, "a3", "Poczta", ["ruszyl"])
    dodaj(baza, "a4", "Poczta", [])
    return baza
