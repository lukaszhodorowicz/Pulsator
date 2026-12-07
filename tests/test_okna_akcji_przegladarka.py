"""Testy okien potwierdzenia i przycisków akcji w Chromium i WebKit: POST, napis, błędy."""

from typing import Any

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.sterowanie import SterownikPulsatora
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.przegladarka import ADRES, Strona, otworz_z_klientem
from tests.test_sledzenie import PROGRAM, UdawanyCrontab

ID = "pulsator:e3eb9e6d73eb"
NAZWA = "statystyki-sklepu"
CRONTAB = "*/15 * * * * ~/bin/materialy.sh >> ~/materialy.log 2>&1  # Materiały\n"


@pytest.fixture
def harmonogram() -> UdawanyHarmonogram:
    return UdawanyHarmonogram()


@pytest.fixture
def strona_pulsatora(kazda_przegladarka: Any, baza: Baza, harmonogram: UdawanyHarmonogram) -> Any:
    """Panel z jednym wstrzymanym automatem Pulsatora; szczegóły automatu otwarte."""
    baza.zapisz_automat(
        Automat(
            id=ID,
            maszyna="m",
            zrodlo="pulsator",
            nazwa=NAZWA,
            polecenie=f"pulsator uruchom {ID}",
            harmonogram_slowami="codziennie o 18:55",
            grupa="Raporty",
            wstrzymany=True,
        )
    )
    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        sterowniki={"pulsator": SterownikPulsatora(harmonogram)},
        dostep=nowy_dostep(),
    )
    s = otworz_z_klientem(kazda_przegladarka, zaloguj(TestClient(aplikacja)))
    s.click(f'.wiersz[data-id="{ID}"] .nazwa-a')
    s.wait_for_selector("#szuflada.otwarta [data-usun]")
    yield s
    s.close()


@pytest.fixture
def strona_sledzonego(kazda_przegladarka: Any, baza: Baza) -> Any:
    """Panel ze śledzonym automatem crona; szczegóły otwarte. Daje stronę, crontab i id."""
    polecenia = UdawanyCrontab(CRONTAB, baza.sciezka.parent / "kopie-crontaba")

    def zrodla() -> dict[str, Any]:
        return {"cron": ZrodloCron(polecenia, StalyZegar(TERAZ), maszyna="m", uzytkownik="u")}

    zbierz(baza, zrodla(), TERAZ)
    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        zrodla=zrodla,
        polecenia=polecenia,
        dostep=nowy_dostep(),
        program=PROGRAM,
    )
    klient = zaloguj(TestClient(aplikacja))
    cel = baza.automaty()[0]
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200
    s = otworz_z_klientem(kazda_przegladarka, klient)
    s.click(f'.wiersz[data-id="{cel.id}"] .nazwa-a')
    s.wait_for_selector("#szuflada.otwarta [data-przestan-sledzic]")
    yield s, polecenia, cel.id
    s.close()


def _wyslane(strona: Strona) -> list[str]:
    """Zbiera ścieżki żądań POST wysłanych przez stronę od tej chwili."""
    wyslane: list[str] = []
    strona.on(
        "request", lambda z: wyslane.append(z.url.removeprefix(ADRES)) if z.method == "POST" else 0
    )
    return wyslane


def _otworz_okno_usuwania(s: Strona) -> None:
    s.click("#szuflada [data-usun]")
    s.wait_for_selector("#tlo-usun.otwarte #usun-potwierdz")


def test_S7_S31_usun_na_stale_wysyla_post_zamyka_okno_i_automat_znika(
    strona_pulsatora: Strona, baza: Baza, harmonogram: UdawanyHarmonogram
) -> None:
    """S7, S31: »Usuń na stałe« wysyła POST, okno się zamyka, automat znika z listy."""
    s = strona_pulsatora
    wyslane = _wyslane(s)
    _otworz_okno_usuwania(s)

    s.click("#usun-potwierdz")
    s.wait_for_selector("#tlo-usun", state="hidden")
    s.wait_for_selector("#szuflada.otwarta", state="detached")
    s.wait_for_selector(f'.wiersz[data-id="{ID}"]', state="detached")

    assert wyslane == ["/api/automat/pulsator%3Ae3eb9e6d73eb/usun"]
    assert harmonogram.wywolania == [("usun", ID)]
    assert baza.automat(ID) is None
    assert NAZWA in s.inner_text("#komunikat")


def test_S7_usuwanie_w_trakcie_pokazuje_usuwam_a_blad_sieci_komunikat_i_aktywny_przycisk(
    strona_pulsatora: Strona, baza: Baza
) -> None:
    """S7: w trakcie napis »Usuwam…«; błąd sieci daje komunikat w oknie i aktywny przycisk."""
    s, n = strona_pulsatora, napisy()
    wstrzymane: list[Any] = []
    s.route("**/api/automat/*/usun", lambda trasa: wstrzymane.append(trasa))
    _otworz_okno_usuwania(s)

    s.click("#usun-potwierdz")
    s.wait_for_function("() => document.getElementById('usun-potwierdz').disabled")
    assert s.inner_text("#usun-potwierdz") == n["trwa_usun"] == "Usuwam…"

    wstrzymane[0].abort("connectionreset")
    s.wait_for_selector("#usun-blad:not([hidden])")
    oczekiwany = n["akcja_blad_polaczenia"].replace("{nazwa}", NAZWA)
    assert s.inner_text("#usun-blad") == oczekiwany
    assert s.is_enabled("#usun-potwierdz")
    assert s.inner_text("#usun-potwierdz") == n["przycisk_usun_na_stale"]
    assert s.is_visible("#tlo-usun [role='dialog']")
    assert baza.automat(ID) is not None

    # Drugie kliknięcie po powrocie sieci usuwa automat.
    s.unroute("**/api/automat/*/usun")
    s.click("#usun-potwierdz")
    s.wait_for_selector("#tlo-usun", state="hidden")
    assert baza.automat(ID) is None


def test_S7_wyjatek_po_odpowiedzi_tez_daje_komunikat_i_aktywny_przycisk(
    strona_pulsatora: Strona,
) -> None:
    """S7: wyjątek w kodzie po kliknięciu nie zostawia wyłączonego przycisku bez słowa."""
    s = strona_pulsatora
    _otworz_okno_usuwania(s)
    s.evaluate("() => { window.fetch = () => { throw new Error('awaria'); }; }")

    s.click("#usun-potwierdz")
    s.wait_for_selector("#usun-blad:not([hidden])")

    assert s.inner_text("#usun-blad")
    assert s.is_enabled("#usun-potwierdz")


def test_S7_okno_bez_wybranego_automatu_zamyka_sie_z_komunikatem(
    strona_pulsatora: Strona,
) -> None:
    """S7: potwierdzenie bez wybranego automatu zamyka okno i mówi dlaczego, nie milczy."""
    s, n = strona_pulsatora, napisy()
    wyslane = _wyslane(s)
    s.click("#zamknij")
    s.evaluate(
        """() => {
            const t = document.getElementById('tlo-usun');
            t.innerHTML = '<div class="okno"><button id="usun-potwierdz">x</button></div>';
            t.classList.add('otwarte');
        }"""
    )

    s.click("#usun-potwierdz")
    s.wait_for_selector("#tlo-usun", state="hidden")

    assert s.inner_text("#komunikat") == n["akcja_brak_automatu"]
    assert s.is_visible("#komunikat")
    assert wyslane == []


def test_S16_przestan_sledzic_wysyla_post_zamyka_okno_i_wraca_sledz_wynik(
    strona_sledzonego: tuple[Strona, UdawanyCrontab, str], baza: Baza
) -> None:
    """S16: »Przestań śledzić« wysyła POST, okno się zamyka, crontab wraca do oryginału."""
    s, polecenia, ident = strona_sledzonego
    wyslane = _wyslane(s)
    s.click("#szuflada [data-przestan-sledzic]")
    s.wait_for_selector("#tlo-usun.otwarte #przestan-sledzic-potwierdz")

    s.click("#przestan-sledzic-potwierdz")
    s.wait_for_selector("#tlo-usun", state="hidden")
    s.wait_for_selector('#szuflada [data-akcja="sledz"]')

    assert len(wyslane) == 1 and wyslane[0].endswith("/sledz")
    assert polecenia.crontab == CRONTAB
    z_bazy = baza.automat(ident)
    assert z_bazy is not None and z_bazy.sledzony is False
    assert s.locator("#szuflada [data-przestan-sledzic]").count() == 0


def test_S16_przestan_sledzic_blad_sieci_komunikat_w_oknie_i_aktywny_przycisk(
    strona_sledzonego: tuple[Strona, UdawanyCrontab, str],
) -> None:
    """S16: w trakcie napis »Wyłączam śledzenie…«; błąd sieci daje komunikat i aktywny przycisk."""
    s, polecenia, _ = strona_sledzonego
    n = napisy()
    sledzony = polecenia.crontab
    wstrzymane: list[Any] = []
    s.route("**/api/automat/*/sledz", lambda trasa: wstrzymane.append(trasa))
    s.click("#szuflada [data-przestan-sledzic]")
    s.wait_for_selector("#tlo-usun.otwarte #przestan-sledzic-potwierdz")

    s.click("#przestan-sledzic-potwierdz")
    s.wait_for_function("() => document.getElementById('przestan-sledzic-potwierdz').disabled")
    assert s.inner_text("#przestan-sledzic-potwierdz") == n["trwa_przestan_sledzic"]

    wstrzymane[0].abort("connectionreset")
    s.wait_for_selector("#przestan-sledzic-blad:not([hidden])")
    assert "Materiały" in s.inner_text("#przestan-sledzic-blad")
    assert s.is_enabled("#przestan-sledzic-potwierdz")
    assert s.inner_text("#przestan-sledzic-potwierdz") == n["przycisk_przestan_sledzic"]
    assert polecenia.crontab == sledzony


def test_S6_przycisk_akcji_w_szczegolach_w_trakcie_i_po_bledzie_sieci(
    strona_pulsatora: Strona, harmonogram: UdawanyHarmonogram
) -> None:
    """S6: »Wznów« w trakcie mówi »Wznawiam…«; błąd sieci daje komunikat i aktywny przycisk."""
    s, n = strona_pulsatora, napisy()
    wstrzymane: list[Any] = []
    s.route("**/api/automat/*/wznow", lambda trasa: wstrzymane.append(trasa))
    guzik = '#szuflada [data-akcja="wznow"]'

    s.click(guzik)
    s.wait_for_function(f"() => document.querySelector('{guzik}').disabled")
    assert s.inner_text(guzik) == n["trwa_wznow"]

    wstrzymane[0].abort("connectionreset")
    s.wait_for_function(f"() => !document.querySelector('{guzik}').disabled")
    assert s.inner_text("#komunikat") == n["akcja_blad_polaczenia"].replace("{nazwa}", NAZWA)
    assert s.inner_text(guzik) == n["przycisk_wznow"]
    assert harmonogram.wywolania == []

    s.unroute("**/api/automat/*/wznow")
    s.click(guzik)
    s.wait_for_selector('#szuflada [data-akcja="wstrzymaj"]')
    assert harmonogram.wywolania == [("wznow", ID)]
