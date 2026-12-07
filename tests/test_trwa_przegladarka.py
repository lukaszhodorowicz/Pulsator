"""Testy przeglądarki: pasek »Teraz pracuje«, poświata wiersza i ikony trwa/klepsydra (S36, S37)."""

from datetime import timedelta

from pulsator.baza import Baza
from pulsator.model import Przebieg
from pulsator.napisy import napisy
from tests.conftest import TERAZ
from tests.przegladarka import Otworz, Strona, dodaj

START = TERAZ - timedelta(seconds=12)
ANIMACJA = "s => getComputedStyle(document.querySelector(s), '::before').animationName"


def _w_toku(baza: Baza, ident: str, start: object = START) -> int:
    numer = baza.zacznij_przebieg(Przebieg(ident, start, "ruszyl"), TERAZ - timedelta(hours=1))  # type: ignore[arg-type]
    assert numer is not None
    return numer


def _pasek(strona: Strona) -> str:
    return " ".join(strona.inner_text("#pasek-trwa").split())


def test_S36_pasek_pokazuje_trwajacy_automat_i_znika_po_koncu(otworz: Otworz, baza: Baza) -> None:
    """S36: pasek »Teraz pracuje« ma nazwę i licznik sekund, a po końcu przebiegu znika."""
    dodaj(baza, "a1", "Poczta", ["udany"], nazwa="indeks_notatek", sledzony=True)
    dodaj(baza, "a2", "Poczta", ["udany"])
    numer = _w_toku(baza, "a1")
    s = otworz(zegar=True)
    s.wait_for_selector("#pasek-trwa:not([hidden])")
    assert _pasek(s) == f"{napisy()['trwa_teraz']} indeks_notatek 0:12"
    s.clock.run_for(3000)
    assert _pasek(s).endswith("indeks_notatek 0:15")

    wiersz = s.locator('.wiersz[data-id="a1"]')
    assert "trwa" in (wiersz.get_attribute("class") or "").split()
    assert s.evaluate(ANIMACJA, '.wiersz[data-id="a1"]') == "obieg-trwa"
    ikona = wiersz.locator(".stan.s-trwa")
    assert ikona.locator('svg[data-ikona="trwa"]').count() == 1
    assert ikona.get_attribute("data-tip") == napisy()["stan_trwa"]
    assert s.locator('.wiersz[data-id="a2"].trwa').count() == 0

    koniec = Przebieg("a1", START, "udany", koniec=TERAZ, kod=0, czas_s=12.0)
    baza.zakoncz_przebieg(numer, koniec)
    s.clock.run_for(5000)
    s.wait_for_selector("#pasek-trwa", state="hidden")
    s.wait_for_selector('.wiersz[data-id="a1"]:not(.trwa) .stan.s-ok')


def test_S36_automat_pojawia_sie_na_pasku_w_5_s_od_startu(otworz: Otworz, baza: Baza) -> None:
    """S36: panel pyta co 5 s; automat, który ruszył po otwarciu, pojawia się bez odświeżania."""
    dodaj(baza, "a1", "Poczta", ["udany"], sledzony=True)
    s = otworz(zegar=True)
    assert s.locator("#pasek-trwa").is_hidden()
    _w_toku(baza, "a1", TERAZ)
    s.clock.run_for(5000)
    s.wait_for_selector("#pasek-trwa:not([hidden])")
    s.wait_for_selector('.wiersz[data-id="a1"].trwa')
    assert _pasek(s) == f"{napisy()['trwa_teraz']} Automat a1 0:00"


def test_S36_sesja_agenta_wyrozniona_a_klik_w_nazwe_otwiera_szczegoly(
    otworz: Otworz, baza: Baza
) -> None:
    """S36: sesja agenta ma znak »(agent)« i własny kolor; klik w nazwę otwiera szczegóły."""
    dodaj(baza, "a1", "Poczta", ["udany"], sledzony=True)
    dodaj(baza, "a2", "Poczta", [], nazwa="statystyki-sklepu", skill="statystyki")
    _w_toku(baza, "a1")
    _w_toku(baza, "a2", TERAZ - timedelta(seconds=105))
    s = otworz()
    s.wait_for_selector("#pasek-trwa:not([hidden])")
    tekst = _pasek(s)
    assert tekst == f"{napisy()['trwa_teraz']} statystyki-sklepu (agent) 1:45 Automat a1 0:12"
    kolor = "e => getComputedStyle(e).color"
    agent = s.locator('.trwa-poz[data-otworz="a2"]')
    assert "agent" in (agent.get_attribute("class") or "").split()
    zwykly = s.locator('.trwa-poz[data-otworz="a1"] .trwa-nazwa')
    assert agent.locator(".trwa-nazwa").evaluate(kolor) != zwykly.evaluate(kolor)
    assert s.locator('.wiersz[data-id="a2"].trwa.agent').count() == 1
    assert s.locator('.wiersz[data-id="a1"].trwa.agent').count() == 0

    agent.locator(".trwa-nazwa").click()
    s.wait_for_selector("#szuflada.otwarta")
    assert s.inner_text("#szuflada h3") == "statystyki-sklepu"
    pierwszy = s.locator("#szuflada .lista-p .stan").first
    assert pierwszy.locator('svg[data-ikona="trwa"]').count() == 1
    assert pierwszy.get_attribute("title") == napisy()["wynik_trwa"]


def test_S36_bez_ruchu_stala_ramka_zamiast_animacji(otworz: Otworz, baza: Baza) -> None:
    """S36: przy prefers-reduced-motion wiersz ma stałą ramkę, bez obiegającej poświaty."""
    dodaj(baza, "a1", "Poczta", ["udany"], sledzony=True)
    _w_toku(baza, "a1")
    s = otworz()
    s.wait_for_selector('.wiersz[data-id="a1"].trwa')
    s.emulate_media(reduced_motion="reduce")
    assert s.evaluate(ANIMACJA, '.wiersz[data-id="a1"]') == "none"
    tlo = "s => getComputedStyle(document.querySelector(s), '::before').backgroundImage"
    assert s.evaluate(tlo, '.wiersz[data-id="a1"]') == "none"
    ramka = "s => getComputedStyle(document.querySelector(s), '::before').backgroundColor"
    assert s.evaluate(ramka, '.wiersz[data-id="a1"]') == "rgb(59, 111, 216)"


def test_S37_cron_bez_sledzenia_nie_ma_paska_ani_poswiaty(otworz: Otworz, baza: Baza) -> None:
    """S37: automat z crona bez śledzenia, który »ruszył«, nie jest pokazywany jako trwający."""
    dodaj(baza, "a1", "Poczta", ["ruszyl"])
    s = otworz()
    assert s.locator("#pasek-trwa").is_hidden()
    assert s.locator(".wiersz.trwa").count() == 0


def test_S25_czeka_na_pierwszy_przebieg_ma_klepsydre(otworz: Otworz, baza: Baza) -> None:
    """S25: stan »czeka na pierwszy przebieg« rysuje klepsydra z zestawu ikon."""
    dodaj(baza, "a1", "Poczta", [])
    s = otworz()
    ikona = s.locator('.wiersz[data-id="a1"] .stan.s-czeka')
    assert ikona.locator('svg[data-ikona="klepsydra"]').count() == 1
    assert ikona.get_attribute("data-tip") == napisy()["stan_czeka"]
