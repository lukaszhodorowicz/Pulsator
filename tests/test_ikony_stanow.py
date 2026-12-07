"""Testy ikon stanów: jeden zestaw SVG zamiast znaków tekstu we wszystkich miejscach panelu."""

import re
from pathlib import Path

import pytest

from pulsator.baza import Baza
from pulsator.napisy import napisy
from tests.przegladarka import Otworz, Strona, automat, chwila, dodaj, udawany_stan

STATYCZNE = Path(__file__).parent.parent / "pulsator" / "panel" / "statyczne"
ZNAKI_TEKSTU = "◷✓✕↷⏸"

# Stan automatu → (kształt ikony, klasa koloru).
WIERSZE = {
    "dziala": ("ptaszek", "s-ok"),
    "padlo": ("krzyzyk", "s-blad"),
    "spozniony": ("wykrzyknik", "s-spozniony"),
    "bez_wyniku": ("pytajnik", "s-bez_wyniku"),
    "czeka": ("klepsydra", "s-czeka"),
    "chodzi": ("kropka", "s-ok"),
    "stoi": ("kwadrat", "s-blad"),
}


def _ikony(strona: Strona, wybor: str) -> list[dict[str, str]]:
    """Atrybuty każdej ikony SVG pod wyborem."""
    return strona.eval_on_selector_all(
        f"{wybor} svg.ikona",
        """l => l.map(s => ({ ksztalt: s.dataset.ikona, widok: s.getAttribute('viewBox'),
            kreska: s.getAttribute('stroke-width'),
            szer: String(s.getBoundingClientRect().width) }))""",
    )


@pytest.mark.parametrize("plik", sorted(p.name for p in STATYCZNE.iterdir()))
def test_kod_strony_bez_znakow_tekstu_jako_ikon_stanu(plik: str) -> None:
    """Kod strony nie rysuje stanów znakami ◷ ✓ ✕ ↷ ⏸, które czcionki rysują różnie."""
    tekst = (STATYCZNE / plik).read_text(encoding="utf-8")
    assert not re.findall(f"[{ZNAKI_TEKSTU}]", tekst)


def _stan_wszystkich() -> dict[str, object]:
    automaty = [automat(s, "Poczta", s) for s in WIERSZE]
    automaty.append(automat("pauza", "Poczta", "dziala", wstrzymany=True))
    automaty[1]["bledy_lista"] = [chwila(-10)]
    automaty[2]["ostatni"] = {"t": chwila(-90), "wynik": "udany"}
    return udawany_stan(*automaty)


def test_S3_wiersz_ma_ikone_svg_kazdego_stanu_z_kolorem_i_podpowiedzia(otworz: Otworz) -> None:
    """S3: ikona stanu w wierszu to SVG o kształcie i kolorze stanu, z podpowiedzią słowa stanu."""
    s = otworz(_stan_wszystkich())
    for stan, (ksztalt, kolor) in WIERSZE.items():
        ik = s.locator(f'.wiersz[data-id="{stan}"] .stan')
        assert ik.get_attribute("class") == f"stan {kolor}"
        assert ik.locator(f'svg[data-ikona="{ksztalt}"]').count() == 1
        assert ik.get_attribute("data-tip") == napisy()[f"stan_{stan}"]
        assert ik.inner_text().strip() == ""
    znak = '.wiersz[data-id="pauza"] .znak.wstrzymany'
    assert s.locator(f'{znak} svg[data-ikona="pauza"]').count() == 1


def test_kafle_i_zdarzenia_maja_ikony_z_zestawu(otworz: Otworz) -> None:
    """Kafle i dzwonek zdarzeń biorą ikony z tego samego zestawu SVG."""
    s = otworz(_stan_wszystkich())
    kafle = [i["ksztalt"] for i in _ikony(s, ".kafel .ik")]
    assert kafle == ["ptaszek", "krzyzyk", "wykrzyknik", "pytajnik"]
    s.click("#dzwonek")
    blad = s.locator('#zdarzenia li[data-otworz="padlo"] .stan.s-blad')
    assert blad.locator('svg[data-ikona="krzyzyk"]').count() == 1
    assert blad.get_attribute("data-tip") == napisy()["wynik_blad"]
    spoz = s.locator('#zdarzenia li[data-otworz="spozniony"] .stan.s-spozniony')
    assert spoz.locator('svg[data-ikona="wykrzyknik"]').count() == 1
    assert spoz.get_attribute("data-tip") == napisy()["stan_spozniony"]


def test_wszystkie_ikony_ta_sama_siatka_i_kreska(otworz: Otworz) -> None:
    """Jeden zestaw: ta sama siatka 16×16, ta sama grubość kreski i rozmiar w kółku stanu."""
    s = otworz(_stan_wszystkich())
    s.click("#dzwonek")
    wszystkie = _ikony(s, "body")
    assert len(wszystkie) >= 12
    assert {(i["widok"], i["kreska"]) for i in wszystkie} == {("0 0 16 16", "2")}
    assert {i["szer"] for i in _ikony(s, ".wiersz .stan")} == {"16"}


def test_szuflada_i_lista_przebiegow_maja_ikony_z_zestawu(otworz: Otworz, baza: Baza) -> None:
    """Szczegóły i lista przebiegów: SVG w kolorze wyniku, podpowiedź to słowo wyniku."""
    dodaj(baza, "a1", "Poczta", ["zablokowany", "pominiety", "ruszyl", "blad", "udany"])
    s = otworz()
    s.click('.wiersz[data-id="a1"] .nazwa-a')
    s.wait_for_selector("#szuflada.otwarta")
    glowna = s.locator("#szuflada > .stan")
    assert glowna.locator('svg[data-ikona="ptaszek"]').count() == 1
    assert glowna.get_attribute("title") == napisy()["stan_dziala"]
    oczekiwane = [
        ("udany", "ptaszek", "s-ok"),
        ("blad", "krzyzyk", "s-blad"),
        ("ruszyl", "pytajnik", "s-bez_wyniku"),
        ("pominiety", "pominiecie", "s-pominiety"),
        ("zablokowany", "krzyzyk", "s-blad"),
    ]
    ikony = s.locator("#szuflada .lista-p .stan")
    assert ikony.count() == len(oczekiwane)
    for i, (wynik, ksztalt, kolor) in enumerate(oczekiwane):
        ik = ikony.nth(i)
        assert kolor in (ik.get_attribute("class") or "").split()
        assert ik.locator(f'svg[data-ikona="{ksztalt}"]').count() == 1
        assert ik.get_attribute("title") == napisy()[f"wynik_{wynik}"]
