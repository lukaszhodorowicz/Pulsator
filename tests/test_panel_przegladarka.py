"""Testy panelu w przeglądarce (Playwright): kafle z /api/stan, filtr, grupy i wiersze."""

from pulsator.baza import Baza
from pulsator.napisy import napisy
from tests.przegladarka import (
    Otworz,
    automat,
    chwila,
    kafle,
    udawany_stan,
    widoczne_wiersze,
)


def test_kafle_pokazuja_liczby_ze_stanu_z_api(otworz: Otworz, baza_z_automatami: Baza) -> None:
    """S1: kafle liczą automaty z /api/stan: działa (z czekającymi), padło, spóźnione, brak."""
    s = otworz()
    assert s.licznik_stanu == 1
    assert kafle(s) == list("2101")
    assert napisy()["kafel_dziala"] in s.inner_text("#kafle")
    assert s.inner_text("#nazwa-maszyny")


def test_kafle_licza_spoznione_i_uslugi(otworz: Otworz) -> None:
    """S1, S14: stojąca usługa liczy się jako padła, chodząca jako działająca."""
    s = otworz(
        udawany_stan(
            automat("a", "G", "spozniony"),
            automat("b", "G", "stoi", rodzaj="ciagly"),
            automat("c", "G", "chodzi", rodzaj="ciagly"),
            automat("d", "G", "padlo"),
        )
    )
    assert kafle(s) == list("1210")


def test_klik_w_kafel_filtruje_liste(otworz: Otworz, baza_z_automatami: Baza) -> None:
    """S2: klik w kafel pokazuje tylko automaty w tym stanie; drugi klik zdejmuje filtr."""
    s = otworz()
    s.click('[data-filtr="padlo"]')
    assert widoczne_wiersze(s) == ["a2"]
    assert s.get_attribute('[data-filtr="padlo"]', "aria-pressed") == "true"
    s.click('[data-filtr="dziala"]')
    assert sorted(widoczne_wiersze(s)) == ["a1", "a4"]
    s.click('[data-filtr="dziala"]')
    assert sorted(widoczne_wiersze(s)) == ["a1", "a2", "a3", "a4"]


def test_grupa_z_problemem_na_gorze_i_pasek_zdrowia(
    otworz: Otworz, baza_z_automatami: Baza
) -> None:
    """Grupa z padłym automatem stoi na górze, pasek zdrowia ma odcinek na każdy obecny stan."""
    s = otworz()
    grupy = s.eval_on_selector_all(".grupa", "g => g.map(x => x.dataset.grupa)")
    assert grupy == ["Forum", "Poczta"]
    assert s.locator('.grupa[data-grupa="Poczta"] .zdrowie i').count() == 2  # działa i bez wyniku


def test_wiersz_ma_slupki_ostatni_i_odsetek(otworz: Otworz, baza_z_automatami: Baza) -> None:
    """S3, S4: słupki w kolorze wyniku, „ostatni” i odsetek udanych z 7 dni."""
    s = otworz()
    w = '.wiersz[data-id="a2"]'
    assert s.locator(f"{w} .seria i.ok").count() == 1
    assert s.locator(f"{w} .seria i.blad").count() == 1
    assert s.locator(f"{w} .seria i").count() == 30
    assert napisy()["min_temu"].replace("{n}", "15") in s.inner_text(f"{w} .ostatni")
    assert s.inner_text(f"{w} .proc") == "50,0%"
    assert s.inner_text('.wiersz[data-id="a4"] .ostatni') == napisy()["jeszcze_nie"]


def test_wiersz_ma_pierscien_do_nastepnego(otworz: Otworz) -> None:
    """S5: pierścień i napis, za ile automat ruszy następny raz."""
    a = automat(
        "a", "G", "dziala", ostatni={"t": chwila(-10), "wynik": "udany"}, nastepny=chwila(5)
    )
    s = otworz(udawany_stan(a))
    tekst = s.inner_text('.wiersz[data-id="a"] .pierscien')
    assert tekst == napisy()["za_min"].replace("{n}", "5")
    assert s.locator('.wiersz[data-id="a"] .pierscien svg circle').count() == 2


def test_wiersz_uslugi_pokazuje_chodzi_od(otworz: Otworz) -> None:
    """S13, S14: wiersz automatu ciągłego mówi „chodzi od …” albo „stoi od …” (też dla padlo)."""
    chodzi = automat("c", "G", "chodzi", rodzaj="ciagly", usluga={"od": chwila(-90), "restarty": 2})
    stoi = automat("s", "G", "stoi", rodzaj="ciagly", ostatni={"t": chwila(-30), "wynik": "blad"})
    padlo = automat("p", "G", "padlo", rodzaj="ciagly", ostatni={"t": chwila(-20), "wynik": "blad"})
    s = otworz(udawany_stan(chodzi, stoi, padlo))
    wc, ws, wp = '.wiersz[data-id="c"]', '.wiersz[data-id="s"]', '.wiersz[data-id="p"]'
    assert napisy()["chodzi_od"].split("{")[0].strip() in s.inner_text(wc)
    assert s.locator(f"{wc} .usluga.chodzi").count() == 1
    for w in (ws, wp):
        assert napisy()["stoi_od"].split("{")[0].strip() in s.inner_text(w)
        assert s.locator(f"{w} .usluga.stoi").count() == 1
    for w in (wc, ws, wp):
        assert s.locator(f"{w} .seria").count() == 0
        assert s.locator(f"{w} .pierscien").count() == 0


def test_tarcza_poziomu_zgody_w_wierszu_sesji(otworz: Otworz) -> None:
    """Wiersz sesji agenta ma ikonę tarczy z poziomem zgody i działającym stylem .tarcza."""
    sesja = automat("k", "G", "dziala", skill="poczta", poziom_zgody="bypassPermissions")
    s = otworz(udawany_stan(sesja, automat("z", "G", "dziala")))
    tarcza = s.locator('.wiersz[data-id="k"] .tarcza')
    assert tarcza.count() == 1
    assert napisy()["zgoda_bypassPermissions"] in (tarcza.get_attribute("data-tip") or "")
    styl = tarcza.evaluate(
        "el => ({d: getComputedStyle(el).display, s: getComputedStyle(el).flexShrink})"
    )
    assert styl == {"d": "flex", "s": "0"}
    assert s.locator('.wiersz[data-id="z"] .tarcza').count() == 0


def test_klik_w_wiersz_otwiera_szuflade(otworz: Otworz, baza_z_automatami: Baza) -> None:
    """Panel ma szufladę z Pulsator-9: klik w wiersz automatu otwiera jego szczegóły."""
    s = otworz()
    s.click('.wiersz[data-id="a2"] .nazwa-a')
    s.wait_for_selector("#szuflada.otwarta")
    assert "Automat a2" in s.inner_text("#szuflada")
