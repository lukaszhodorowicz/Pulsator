"""Testy przycisku »Usuń« i okna potwierdzenia w przeglądarce (Playwright)."""

from typing import Any
from urllib.parse import urlsplit

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.sterowanie import SterownikPulsatora
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.przegladarka import ADRES, Otworz, dodaj


def _otworz_z_klientem(przegladarka: Any, klient: TestClient) -> Any:
    strona = przegladarka.new_page(viewport={"width": 1400, "height": 1000})

    def obsluz(route: Any) -> None:
        zap = route.request
        czesci = urlsplit(zap.url)
        sciezka = czesci.path + (f"?{czesci.query}" if czesci.query else "")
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
    strona.goto(f"{ADRES}/")
    strona.wait_for_selector("#kafle .kafel")
    return strona


def test_S7_S31_przycisk_usun_tylko_przy_wstrzymanym(otworz: Otworz, baza: Baza) -> None:
    """Przycisk »Usuń« widać w szczegółach tylko przy wstrzymanym automacie, obok »Wznów«."""
    dodaj(baza, "aktywny", "G", ["udany"], nazwa="Aktywny", wstrzymany=False)
    dodaj(baza, "wstrzymany", "G", ["udany"], nazwa="Wstrzymany", wstrzymany=True)
    s = otworz()

    s.click('.wiersz[data-id="aktywny"] .nazwa-a')
    s.wait_for_selector("#szuflada.otwarta")
    assert s.locator("#szuflada [data-usun]").count() == 0
    assert s.locator('#szuflada [data-akcja="wstrzymaj"]').count() == 1

    s.click('.wiersz[data-id="wstrzymany"] .nazwa-a')
    s.wait_for_selector("#szuflada [data-usun]")
    przyciski = s.eval_on_selector_all(
        "#szuflada .przyciski button", "b => b.map(x => x.textContent)"
    )
    assert napisy()["przycisk_wznow"] in przyciski
    assert napisy()["przycisk_usun"] in przyciski
    assert (
        przyciski.index(napisy()["przycisk_usun"])
        == przyciski.index(napisy()["przycisk_wznow"]) + 1
    )


def test_S7_S31_okno_potwierdzenia_lista_i_usuniecie_na_stale(
    przegladarka: Any, baza: Baza
) -> None:
    """Klik »Usuń« otwiera potwierdzenie z listą tego, co zniknie, i przyciskiem »Usuń na stałe«."""
    harmonogram = UdawanyHarmonogram()
    baza.zapisz_automat(
        Automat(
            id="pulsator:p1",
            maszyna="m",
            zrodlo="pulsator",
            nazwa="Poranny raport",
            polecenie="pulsator uruchom pulsator:p1",
            harmonogram_slowami="codziennie 07:00",
            grupa="Raporty",
            wstrzymany=True,
        )
    )
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                sterowniki={"pulsator": SterownikPulsatora(harmonogram)},
                dostep=nowy_dostep(),
            )
        )
    )
    s = _otworz_z_klientem(przegladarka, klient)
    try:
        s.click('.wiersz[data-id="pulsator:p1"] .nazwa-a')
        s.wait_for_selector("#szuflada [data-usun]")
        s.click("#szuflada [data-usun]")
        s.wait_for_selector("#tlo-usun.otwarte [role='dialog']")

        okno = s.inner_text("#tlo-usun")
        assert "Poranny raport" in okno
        assert "pulsator:p1" in okno
        assert s.locator("#tlo-usun .lista-usun li").count() >= 2
        assert s.inner_text("#usun-potwierdz") == napisy()["przycisk_usun_na_stale"]

        # Anulowanie nic nie usuwa
        s.click("#usun-anuluj")
        s.wait_for_selector("#tlo-usun", state="hidden")
        assert harmonogram.wywolania == []
        assert baza.automat("pulsator:p1") is not None

        # Potwierdzenie usuwa automat i znika on z panelu
        s.click("#szuflada [data-usun]")
        s.wait_for_selector("#tlo-usun.otwarte")
        s.click("#usun-potwierdz")
        s.wait_for_selector("#tlo-usun", state="hidden")
        s.wait_for_selector("#szuflada.otwarta", state="detached")
        s.wait_for_function("() => document.querySelectorAll('.wiersz').length === 0")
        assert harmonogram.wywolania == [("usun", "pulsator:p1")]
        assert baza.automat("pulsator:p1") is None
    finally:
        s.close()
