"""Testy panelu w przeglądarce: oś doby, odświeżanie, bok, szukanie i przeciąganie."""

from pulsator.baza import Baza
from pulsator.napisy import napisy
from tests.przegladarka import (
    Otworz,
    automat,
    chwila,
    dodaj,
    udawany_stan,
    widoczne_wiersze,
)


def test_os_doby_rozwija_grupe(otworz: Otworz) -> None:
    """S6: pas na grupę z przebiegami z doby i zaplanowanymi; klik rozwija pasy automatów."""
    os = [[0, 0, 0] for _ in range(96)]
    os[95], os[90] = [1, 0, 0], [0, 1, 0]
    przyszle = [0] * 48
    przyszle[1] = 1
    s = otworz(
        udawany_stan(
            automat("a", "Poczta", "dziala", os=os, przyszle=przyszle),
            automat("b", "Poczta", "czeka"),
        )
    )
    pas = '.pas.grupowy:has([data-doba="Poczta"])'
    assert s.locator(f"{pas} .komorki i").count() == 144
    assert s.locator(f"{pas} .komorki i.ok").count() == 1
    assert s.locator(f"{pas} .komorki i.blad").count() == 1
    assert s.locator(f"{pas} .komorki i.plan").count() == 1
    assert s.locator(".pas.szczegol").count() == 0
    s.click('[data-doba="Poczta"]')
    assert s.locator(".pas.szczegol").count() == 2


def test_odswiezanie_co_30_s_nie_gubi_rozwinietych_grup(
    otworz: Otworz, baza_z_automatami: Baza
) -> None:
    """S6: co 30 s panel pobiera stan na nowo, a rozwinięte grupy na osi zostają rozwinięte."""
    s = otworz(zegar=True)
    s.click('[data-doba="Poczta"]')
    dodaj(baza_z_automatami, "a5", "Poczta", ["blad"])
    s.clock.run_for(31_000)
    s.wait_for_function(
        "() => document.querySelector('[data-filtr=\"padlo\"] .licz').textContent === '2'"
    )
    assert s.licznik_stanu == 2
    assert s.locator(".pas.szczegol").count() == 4
    assert s.get_attribute('[data-doba="Poczta"]', "aria-expanded") == "true"


def test_najblizej_i_zdarzenia(otworz: Otworz) -> None:
    """Boczna kolumna: najbliższe przebiegi po kolei i ostatnie błędy."""
    a = automat("a", "G", "dziala", nastepny=chwila(30))
    b = automat(
        "b", "G", "padlo", nastepny=chwila(5), bledy_lista=[{"t": chwila(-20), "powod": "kod 1"}]
    )
    c = automat("c", "G", "padlo", bledy_lista=[chwila(-5)])
    s = otworz(udawany_stan(a, b, c))
    najb = s.eval_on_selector_all("#najblizej li", "l => l.map(x => x.dataset.otworz)")
    assert najb == ["b", "a"]
    zd = s.eval_on_selector_all("#zdarzenia li", "l => l.map(x => x.dataset.otworz)")
    assert zd == ["c", "b"]


def test_wyszukiwanie_zaweza_liste(otworz: Otworz, baza_z_automatami: Baza) -> None:
    s = otworz()
    s.fill("#szukaj", "automat a3")
    assert widoczne_wiersze(s) == ["a3"]
    s.fill("#szukaj", "nic takiego")
    assert widoczne_wiersze(s) == []
    assert napisy()["nic_nie_pasuje"] in s.inner_text("#grupy")


def test_przeciagniecie_do_innej_grupy_zostaje_po_odswiezeniu(
    otworz: Otworz, baza_z_automatami: Baza
) -> None:
    """S23: przeciągnięcie wiersza do innej grupy woła API i zostaje po przeładowaniu strony."""
    s = otworz()
    s.drag_and_drop('.wiersz[data-id="a1"] .uchwyt', '.grupa[data-grupa="Forum"]')
    s.wait_for_selector('.grupa[data-grupa="Forum"] .wiersz[data-id="a1"]')
    assert next(a for a in baza_z_automatami.automaty() if a.id == "a1").grupa == "Forum"
    s.reload()
    s.wait_for_selector('.grupa[data-grupa="Forum"] .wiersz[data-id="a1"]')
