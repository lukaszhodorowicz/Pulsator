"""Testy w przeglądarce: układ panelu bez kolumny bocznej, dzwonek zdarzeń i oś doby bez paska."""

import pytest

from pulsator.baza import Baza
from pulsator.napisy import napisy
from tests.przegladarka import Otworz, Strona, automat, chwila, dodaj, udawany_stan

SZEROKOSCI = [1440, 1024]


def _stan() -> dict[str, object]:
    os = [[1, 0, 0] for _ in range(96)]
    return udawany_stan(
        automat("a", "Poczta", "dziala", os=os, nastepny=chwila(30)),
        automat("b", "Poczta", "padlo", bledy_lista=[{"t": chwila(-20), "powod": "kod 1"}]),
        automat("c", "Forum", "padlo", bledy_lista=[chwila(-5), chwila(-60 * 30)]),
        automat("d", "Forum", "spozniony", ostatni={"t": chwila(-90), "wynik": "udany"}),
        automat("e", "Forum", "spozniony", ostatni={"t": chwila(-95), "wynik": "udany"}),
        automat("f", "Forum", "spozniony", ostatni={"t": chwila(-99), "wynik": "udany"}),
    )


def _na_szerokosci(otworz: Otworz, szerokosc: int) -> Strona:
    s = otworz(_stan())
    s.set_viewport_size({"width": szerokosc, "height": 900})
    s.wait_for_timeout(100)
    return s


@pytest.mark.parametrize("szerokosc", SZEROKOSCI)
def test_S6_os_doby_bez_poziomego_przewijania(otworz: Otworz, szerokosc: int) -> None:
    """S6: oś »Ostatnia doba i najbliższe 12 godzin« mieści się w szerokości od 1024 px."""
    s = _na_szerokosci(otworz, szerokosc)
    s.click('[data-doba="Poczta"]')
    wymiary = s.eval_on_selector(".doba", "d => [d.scrollWidth, d.clientWidth]")
    assert wymiary[0] == wymiary[1]
    assert s.locator('.pas.grupowy:has([data-doba="Poczta"]) .komorki i').count() == 144
    # Etykiety godzin nie nachodzą na siebie: co 2 albo 3 godziny, gdy brakuje miejsca.
    ramki = s.eval_on_selector_all(
        "#doba .os span:not(.teraz-napis)",
        "l => l.map(x => { const r = x.getBoundingClientRect(); return [r.left, r.right]; })",
    )
    assert len(ramki) >= 7
    for (_, prawy), (lewy, _) in zip(ramki, ramki[1:], strict=False):
        assert prawy <= lewy


def test_S6_na_telefonie_os_moze_sie_przewijac(otworz: Otworz) -> None:
    """S6: na wąskim ekranie oś zachowuje czytelne kratki i przewija się w poziomie."""
    s = _na_szerokosci(otworz, 390)
    wymiary = s.eval_on_selector(".doba", "d => [d.scrollWidth, d.clientWidth]")
    assert wymiary[0] > wymiary[1]


@pytest.mark.parametrize("szerokosc", SZEROKOSCI)
def test_brak_kolumny_najblizej_i_grupy_na_cala_szerokosc(otworz: Otworz, szerokosc: int) -> None:
    """Panel nie ma »Najbliżej« ani kolumny bocznej; grupy są tak szerokie jak oś doby."""
    s = _na_szerokosci(otworz, szerokosc)
    assert s.locator("#najblizej").count() == 0
    assert s.locator(".bok").count() == 0
    assert "Najbliżej" not in s.inner_text("body")
    grupy = s.eval_on_selector("#grupy", "g => g.getBoundingClientRect().width")
    doba = s.eval_on_selector(".doba", "d => d.closest('.karta').getBoundingClientRect().width")
    assert abs(grupy - doba) < 1


@pytest.mark.parametrize("szerokosc", SZEROKOSCI)
def test_dzwonek_ostatni_w_naglowku_przy_prawej_krawedzi(otworz: Otworz, szerokosc: int) -> None:
    """Dzwonek jest ostatnim elementem nagłówka, na prawo od przycisku nowego automatu."""
    s = _na_szerokosci(otworz, szerokosc)
    ostatni = s.evaluate(
        "() => document.querySelector('header').lastElementChild"
        ".contains(document.getElementById('dzwonek'))"
    )
    assert ostatni
    dzwonek = s.eval_on_selector("#dzwonek", "d => d.getBoundingClientRect().toJSON()")
    nowy = s.eval_on_selector("#nowy", "d => d.getBoundingClientRect().toJSON()")
    assert dzwonek["left"] >= nowy["right"]
    assert szerokosc - dzwonek["right"] <= 24
    assert s.evaluate("() => document.documentElement.scrollWidth") == szerokosc


def test_dzwonek_liczy_zdarzenia_z_doby_i_rozwija_liste(otworz: Otworz) -> None:
    """Liczba na dzwonku = błędy z 24 godzin i spóźnione automaty; czerwona przy błędach."""
    s = _na_szerokosci(otworz, 1440)
    assert s.inner_text("#dzwonek-licznik") == "5"
    assert "blad" in (s.get_attribute("#dzwonek-licznik", "class") or "")
    assert not s.is_visible("#lista-zdarzen")
    assert s.get_attribute("#dzwonek", "aria-expanded") == "false"
    s.click("#dzwonek")
    assert s.is_visible("#lista-zdarzen")
    assert s.get_attribute("#dzwonek", "aria-expanded") == "true"
    zd = s.eval_on_selector_all("#zdarzenia li", "l => l.map(x => x.dataset.otworz)")
    assert zd == ["c", "b", "d", "e", "f"]
    assert napisy()["zdarzenie_blad"] in s.inner_text("#zdarzenia")


def test_klik_w_zdarzenie_otwiera_szczegoly_a_klik_obok_zamyka(otworz: Otworz, baza: Baza) -> None:
    """Klik w zdarzenie otwiera szczegóły automatu i zwija listę; klik poza listą ją zamyka."""
    dodaj(baza, "b", "G", ["udany", "blad"])
    s = otworz()
    s.click("#dzwonek")
    s.click('#zdarzenia li[data-otworz="b"]')
    s.wait_for_selector("#szuflada.otwarta")
    assert "Automat b" in s.inner_text("#szuflada")
    assert not s.is_visible("#lista-zdarzen")
    s.click("#zamknij")
    s.click("#dzwonek")
    assert s.is_visible("#lista-zdarzen")
    s.click(".karta h2")
    assert not s.is_visible("#lista-zdarzen")


def test_dzwonek_bez_zdarzen(otworz: Otworz) -> None:
    """Bez błędów z doby i bez spóźnionych: brak liczby, a lista mówi, że spokojnie."""
    stary = automat("x", "G", "padlo", bledy_lista=[chwila(-60 * 25)])
    s = otworz(udawany_stan(stary, automat("y", "G", "dziala")))
    assert not s.is_visible("#dzwonek-licznik")
    s.click("#dzwonek")
    assert napisy()["bez_zdarzen"] in s.inner_text("#lista-zdarzen")
    assert s.locator("#zdarzenia li[data-otworz]").count() == 0


def test_plakietka_grupy_na_osi_ma_liczbe_i_slowo(otworz: Otworz) -> None:
    """Zamiast czerwonej kropki przy grupie na osi: plakietka »1 padło«, »3 spóźnione«."""
    s = _na_szerokosci(otworz, 1440)
    poczta = s.inner_text('[data-doba="Poczta"] .plakietka-grupy')
    forum = s.eval_on_selector_all(
        '[data-doba="Forum"] .plakietka-grupy', "l => l.map(x => x.textContent)"
    )
    assert poczta == "1 padło"
    assert forum == ["1 padło", "3 spóźnione"]
    assert s.locator('[data-doba="Poczta"] .plakietka-grupy').is_visible()
    assert "●" not in s.inner_text("#doba")
