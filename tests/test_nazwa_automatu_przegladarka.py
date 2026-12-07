"""Testy długiej nazwy automatu w przeglądarce: jedna linia z wielokropkiem, pełny opis (S5, S7)."""

from pulsator.baza import Baza
from tests.przegladarka import Otworz, Strona, automat, chwila, dodaj, udawany_stan

DLUGA = "Wysyła zaplanowane maile z kolejki wysylka.py i sprawdza bufor " * 3
OPIS = "Odświeżanie indeksu: co 5 min odświeża indeks (automat z laptopa, D-1)"


def _linie(s: Strona, selektor: str) -> float:
    """Ile linii tekstu zajmuje element: wysokość przez wysokość linii."""
    return s.locator(selektor).evaluate(
        "e => e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight)"
    )


def _obciety(s: Strona, selektor: str) -> bool:
    return s.locator(selektor).evaluate(
        "e => e.scrollWidth > e.clientWidth && getComputedStyle(e).textOverflow === 'ellipsis'"
    )


def _stan_z_dluga_nazwa() -> dict:
    a = automat(
        "d", "G", "padlo", nazwa=DLUGA, nastepny=chwila(5),
        ostatni={"t": chwila(-10), "wynik": "blad"}, bledy_lista=[chwila(-10)],
    )  # fmt: skip
    krotki = automat("k", "G", "dziala", nazwa="Kopia", nastepny=chwila(9))
    return udawany_stan(a, krotki)


def test_zdarzenia_i_wiersz_dluga_nazwa_w_jednej_linii(otworz: Otworz) -> None:
    """Zdarzenia w dzwonku i wiersz automatu: długa nazwa w jednej linii z pełną w podpowiedzi."""
    s = otworz(_stan_z_dluga_nazwa())
    s.click("#dzwonek")
    zdarzenie, wiersz = '#zdarzenia li[data-otworz="d"]', '.wiersz[data-id="d"]'
    for nazwa in (f"{zdarzenie} .nazwa-tekst", f"{wiersz} .nazwa-tekst"):
        assert round(_linie(s, nazwa)) == 1
        assert _obciety(s, nazwa)
        assert s.get_attribute(nazwa, "data-tip") == DLUGA


def test_S7_szuflada_pokazuje_pelny_opis_pod_nazwa(otworz: Otworz, baza: Baza) -> None:
    """S7: szuflada szczegółów pokazuje pełny opis jednostki pod krótką nazwą."""
    dodaj(baza, "p", "G", ["udany"], nazwa="Odświeżanie indeksu", opis=OPIS)
    s = otworz()
    s.click('.wiersz[data-id="p"] .nazwa-a')
    s.wait_for_selector("#szuflada.otwarta")
    assert s.inner_text("#szuflada h3") == "Odświeżanie indeksu"
    assert s.inner_text("#szuflada .opis-pelny") == OPIS
