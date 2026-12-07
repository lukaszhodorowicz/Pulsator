"""Testy pola »Nazwa w panelu« w oknie »Dodaj komputer« w przeglądarce z udawanym ssh (S41, S42)."""

from typing import Any

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.zdalne.komputery import lista_komputerow
from tests.przegladarka import otworz_z_klientem
from tests.test_komputery_panel_api import aplikacja_glownego
from tests.test_zdalne_api import wstaw_komputer
from tests.udawany_ssh import UdawanySsh
from tests.udawany_zdalny import przygotuj_zdalny

DLUGO_MS = 60000
NAZWA = "Mac w biurze"
ADRES_MACA = "jan@192.0.2.10"
POZYCJA = f'.komputer-poz[data-komputer="{NAZWA}"]'


def _otworz_okno(strona: Any) -> None:
    strona.click("#przelacznik-komputerow")
    strona.wait_for_selector("#lista-komputerow .komputer-poz")
    strona.click("#dodaj-komputer")
    strona.wait_for_selector("#tlo-komputer.otwarte #nazwa-komputera")


def _placeholder(strona: Any) -> str:
    return strona.get_attribute("#nazwa-komputera", "placeholder")


def test_S41_okno_z_nazwa_instaluje_i_przelacznik_wybiera_komputer_pod_ta_nazwa(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S41: adres i nazwa »Mac w biurze« w oknie; po instalacji przełącznik ma go wybranego."""
    przygotuj_zdalny(udawany_ssh, ADRES_MACA)
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    strona = otworz_z_klientem(przegladarka, klient)
    n = napisy()
    try:
        _otworz_okno(strona)
        okno = strona.inner_text("#tlo-komputer")
        assert n["komputer_dodaj_nazwa"] in okno and n["komputer_dodaj_nazwa_podpowiedz"] in okno
        assert _placeholder(strona) == n["komputer_dodaj_nazwa_przyklad"]

        strona.fill("#adres-komputera", ADRES_MACA)  # placeholder = nazwa przy pustym polu
        assert _placeholder(strona) == "192.0.2.10"
        strona.fill("#nazwa-komputera", NAZWA)
        strona.press("#nazwa-komputera", "Enter")  # Enter w polu nazwy też zaczyna instalację
        strona.wait_for_selector("#nazwa-komputera:disabled")
        assert strona.is_disabled("#adres-komputera")

        strona.wait_for_selector("#postep-komputera li.gotowe", timeout=DLUGO_MS)
        linie = strona.eval_on_selector_all(
            "#postep-komputera li", "e => e.map(x => x.textContent)"
        )
        assert f"Komputer »{NAZWA}« ({ADRES_MACA}) dodany." in linie
        assert linie[-1] == n["komputer_okno_gotowe"].replace("{nazwa}", NAZWA)
        assert strona.is_disabled("#nazwa-komputera")

        strona.wait_for_function(
            f"document.querySelector('#nazwa-maszyny').textContent === '{NAZWA}'"
        )
        assert strona.evaluate("localStorage.getItem('pulsator_komputer')") == NAZWA
        strona.click("#komputer-zamknij")
        strona.wait_for_selector("#tlo-komputer.otwarte", state="detached")
        strona.click("#przelacznik-komputerow")
        strona.wait_for_selector(POZYCJA)
        assert strona.locator(POZYCJA).get_attribute("aria-selected") == "true"
        assert strona.inner_text(f"{POZYCJA} b") == NAZWA
        assert [k.nazwa for k in lista_komputerow(baza)] == [NAZWA]
    finally:
        strona.close()


def test_S41_blad_nazwy_zostawia_okno_z_wpisanymi_polami_i_kursorem_w_nazwie(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S41: zajęta nazwa: błąd w oknie bez »--nazwa«, pola zostają, kursor wraca do nazwy."""
    wstaw_komputer(baza, "Serwer", "vps")
    przygotuj_zdalny(udawany_ssh, "mac")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    strona = otworz_z_klientem(przegladarka, klient)
    try:
        _otworz_okno(strona)
        strona.fill("#adres-komputera", "vps")  # znany adres: placeholder to jego nazwa
        assert _placeholder(strona) == "Serwer"
        strona.fill("#adres-komputera", "mac")
        strona.fill("#nazwa-komputera", "Serwer")
        strona.press("#adres-komputera", "Enter")
        strona.wait_for_selector("#blad-komputera:not([hidden])")
        blad = strona.inner_text("#blad-komputera")
        assert "Nazwę »Serwer« ma już komputer vps" in blad and "--nazwa" not in blad
        assert strona.locator("#tlo-komputer").get_attribute("class") == "tlo-okna otwarte"
        assert strona.input_value("#adres-komputera") == "mac"
        assert strona.input_value("#nazwa-komputera") == "Serwer"
        assert strona.is_enabled("#nazwa-komputera") and strona.is_enabled("#komputer-start")
        assert strona.evaluate("document.activeElement.id") == "nazwa-komputera"
        assert udawany_ssh.wywolania() == []

        strona.fill("#nazwa-komputera", "Żółw 2")  # poprawiona nazwa przechodzi z tego samego okna
        strona.click("#komputer-start")
        strona.wait_for_selector("#postep-komputera li.gotowe", timeout=DLUGO_MS)
        assert strona.is_hidden("#blad-komputera")
        assert [k.nazwa for k in lista_komputerow(baza)] == ["Serwer", "Żółw 2"]
    finally:
        strona.close()


def test_S42_zaktualizuj_i_usun_z_panelu_dla_nazwy_ze_spacja(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S42: przyciski »Zaktualizuj« i »Usuń z panelu« działają dla komputera »Mac w biurze«."""
    przygotuj_zdalny(udawany_ssh, "mac")
    wstaw_komputer(baza, NAZWA, "mac", commit="1111111")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    strona = otworz_z_klientem(przegladarka, klient)
    n = napisy()
    try:
        strona.click("#przelacznik-komputerow")
        strona.click(f"{POZYCJA} [data-zaktualizuj]")
        strona.wait_for_selector("#postep-komputera li.gotowe", timeout=DLUGO_MS)
        gotowe = n["komputer_okno_gotowe_aktualizacja"].replace("{nazwa}", NAZWA)
        assert strona.inner_text("#postep-komputera li.gotowe") == gotowe
        strona.click("#komputer-zamknij")

        strona.click("#przelacznik-komputerow")
        strona.wait_for_selector(POZYCJA)
        assert strona.locator(f"{POZYCJA} [data-zaktualizuj]").count() == 0
        strona.click(f"{POZYCJA} [data-usun-komputer]")
        strona.click("#usun-komputer-potwierdz")
        strona.wait_for_selector("#tlo-komputer.otwarte", state="detached")
        assert lista_komputerow(baza) == []
    finally:
        strona.close()
