"""Testy przełącznika komputerów i okna »Dodaj komputer« w przeglądarce z udawanym ssh (S39-S42)."""

import json
import re
from datetime import timedelta
from typing import Any
from urllib.parse import quote

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.zdalne.odpytywacz import obieg_zdalnych
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, TESTOWA_WERSJA
from tests.przegladarka import (
    ADRES,
    automat,
    dodaj,
    otworz_z_klientem,
    udawany_stan,
    widoczne_wiersze,
)
from tests.test_komputery_panel_api import aplikacja_glownego
from tests.test_zdalne_api import przygotuj_zdalnego_crona, wstaw_komputer
from tests.test_zdalne_odpytywanie import uruchom_async
from tests.udawany_ssh import UdawanySsh
from tests.udawany_zdalny import przygotuj_zdalny

DLUGO_MS = 60000


def _otworz_liste(strona: Any) -> None:
    strona.click("#przelacznik-komputerow")
    strona.wait_for_selector("#lista-komputerow .komputer-poz")


def _wybierz(strona: Any, nazwa: str) -> None:
    _otworz_liste(strona)
    strona.click(f'.komputer-poz[data-komputer="{nazwa}"] .komputer-opis')


def _nazwy_na_liscie(strona: Any) -> list[str]:
    return strona.eval_on_selector_all(
        "#lista-komputerow .komputer-poz b", "e => e.map(x => x.textContent)"
    )


def test_S41_dodanie_przez_okno_pokazuje_postep_i_komputer_na_liscie(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S41: okno »Dodaj komputer« pokazuje linie postępu, a na końcu komputer jest wybrany."""
    przygotuj_zdalny(udawany_ssh, "vps")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    strona = otworz_z_klientem(przegladarka, klient)
    n = napisy()
    try:
        _otworz_liste(strona)
        assert len(_nazwy_na_liscie(strona)) == 1
        strona.click("#dodaj-komputer")
        strona.wait_for_selector("#tlo-komputer.otwarte #adres-komputera")
        okno = strona.inner_text("#tlo-komputer")
        assert n["komputer_dodaj_klucz"] in okno and n["komputer_dodaj_podpowiedz"] in okno
        assert (
            strona.get_attribute("#adres-komputera", "placeholder") == n["komputer_dodaj_przyklad"]
        )

        strona.click("#komputer-start")  # pusty adres: słowa z pl.json, bez instalacji
        assert strona.inner_text("#blad-komputera") == n["komputer_dodaj_puste"]

        strona.fill("#adres-komputera", "vps")
        strona.click("#komputer-start")
        strona.wait_for_selector("#postep-komputera li.gotowe", timeout=DLUGO_MS)
        linie = strona.eval_on_selector_all(
            "#postep-komputera li", "e => e.map(x => x.textContent)"
        )
        assert linie[0] == "Sprawdzam połączenie SSH z vps…"
        assert "Komputer »vps« (vps) dodany." in linie
        assert linie[-1] == n["komputer_okno_gotowe"].replace("{nazwa}", "vps")

        strona.wait_for_function("document.querySelector('#nazwa-maszyny').textContent === 'vps'")
        assert "komputer=vps" in strona.url
        assert strona.evaluate("localStorage.getItem('pulsator_komputer')") == "vps"
        strona.click("#komputer-zamknij")
        strona.wait_for_selector("#tlo-komputer.otwarte", state="detached")
        _otworz_liste(strona)
        assert _nazwy_na_liscie(strona)[1:] == ["vps"]
        assert (
            strona.locator('.komputer-poz[data-komputer="vps"]').get_attribute("aria-selected")
            == "true"
        )
    finally:
        strona.close()


def test_S41_blad_instalacji_w_oknie_slowami_z_pl_json(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    udawany_ssh.zmien_konfig("niedostepne", ["padniety"])
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    strona = otworz_z_klientem(przegladarka, klient)
    try:
        _otworz_liste(strona)
        strona.click("#dodaj-komputer")
        strona.fill("#adres-komputera", "padniety")
        strona.press("#adres-komputera", "Enter")
        strona.wait_for_selector("#blad-komputera:not([hidden])", timeout=DLUGO_MS)
        blad = strona.inner_text("#blad-komputera")
        assert "Nie udało się połączyć z padniety" in blad
        assert "»ssh padniety« łączy się bez pytania o hasło" in blad
        assert strona.is_enabled("#komputer-start") and strona.is_enabled("#adres-komputera")
        assert strona.inner_text("#nazwa-maszyny") != "padniety"
    finally:
        strona.close()


def test_S39_S31_przelaczenie_pokazuje_automaty_tamtego_a_wstrzymaj_dziala_tam(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S39, S31: wybór komputera przełącza listę, dzwonek i szczegóły; »Wstrzymaj« zmienia tam."""
    dodaj(baza, "lokalny", "Poczta", ["blad"], nazwa="Lokalny automat")
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    automat_id, sciezka_zdalnej, plik_crona = przygotuj_zdalnego_crona(home_vps, dane_vps)
    wstaw_komputer(baza, "vps", "vps", commit=TESTOWA_WERSJA.commit)
    uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(TERAZ)))
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    strona = otworz_z_klientem(przegladarka, klient)
    try:
        assert widoczne_wiersze(strona) == ["lokalny"]
        assert strona.is_visible("#dzwonek-licznik")
        assert strona.is_hidden("#pasek-odczytu")

        _wybierz(strona, "vps")
        strona.wait_for_selector(f'.wiersz[data-id="{automat_id}"]')
        assert widoczne_wiersze(strona) == [automat_id]
        assert strona.inner_text("#nazwa-maszyny") == "vps"
        assert "Kopie" in strona.inner_text("#grupy") and "Kopie" in strona.inner_text("#doba")
        assert strona.is_hidden("#dzwonek-licznik")
        assert strona.inner_text("#pasek-odczytu").startswith("Odczyt sprzed ")

        # Wybór zostaje po wejściu na panel bez ?komputer=X (pamięć przeglądarki).
        strona.goto(f"{ADRES}/")
        strona.wait_for_selector(f'.wiersz[data-id="{automat_id}"]')

        wyslane: list[str] = []
        strona.on("request", lambda z: wyslane.append(f"{z.method} {z.url.removeprefix(ADRES)}"))
        strona.click(f'.wiersz[data-id="{automat_id}"] .nazwa-a')
        strona.wait_for_selector('#szuflada.otwarta [data-akcja="wstrzymaj"]')
        assert "Kopia na VPS" in strona.inner_text("#szuflada")
        strona.click('#szuflada [data-akcja="wstrzymaj"]')
        strona.wait_for_selector('#szuflada.otwarta [data-akcja="wznow"]')
        zakodowany = quote(automat_id, safe="")
        assert f"POST /api/automat/{zakodowany}/wstrzymaj?komputer=vps" in wyslane
        assert f"GET /api/automat/{zakodowany}?komputer=vps" in wyslane
        zdalna = Baza(sciezka_zdalnej)
        try:
            zmieniony = zdalna.automat(automat_id)
            assert zmieniony is not None and zmieniony.wstrzymany is True
        finally:
            zdalna.zamknij()
        assert "# pulsator-wstrzymany" in plik_crona.read_text(encoding="utf-8")
        assert baza.automat("lokalny") is not None and not baza.automat("lokalny").wstrzymany  # type: ignore[union-attr]

        # Powrót na ten komputer: znowu lokalne automaty, adres bez ?komputer, bez linii odczytu.
        strona.keyboard.press("Escape")
        _wybierz(strona, "")
        strona.wait_for_selector('.wiersz[data-id="lokalny"]')
        assert widoczne_wiersze(strona) == ["lokalny"]
        assert "komputer=" not in strona.url
        assert strona.evaluate("localStorage.getItem('pulsator_komputer')") is None
        assert strona.is_hidden("#pasek-odczytu")
    finally:
        strona.close()


def _migawka(*automaty: dict[str, Any]) -> str:
    return json.dumps(udawany_stan(*automaty))


def test_S40_brak_polaczenia_pokazuje_linie_z_godzina_i_ostatni_odczyt(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S40: przy błędzie odczytu linia »Brak połączenia z vps od 10:42«, automaty z migawki."""
    wstaw_komputer(
        baza, "vps", "vps", commit=TESTOWA_WERSJA.commit,
        ostatni_odczyt="2026-12-06T10:42:00+00:00",
        ostatni_blad="ssh: connect to host vps port 22: Connection timed out",
        migawka_stanu=_migawka(automat("z1", "Zdalne", "dziala", nazwa="Zdalny automat")),
    )  # fmt: skip
    wstaw_komputer(
        baza, "mac", "jan@mac", commit=TESTOWA_WERSJA.commit,
        ostatni_odczyt=(TERAZ - timedelta(seconds=40)).isoformat(),
        migawka_stanu=_migawka(automat("m1", "Mac", "dziala")),
    )  # fmt: skip
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    strona = otworz_z_klientem(przegladarka, klient)
    try:
        _otworz_liste(strona)
        vps = strona.locator('.komputer-poz[data-komputer="vps"]')
        assert "k-brak" in (vps.locator(".kropka").get_attribute("class") or "")
        assert "brak połączenia od 10:42" in vps.inner_text()
        strona.click('.komputer-poz[data-komputer="vps"] .komputer-opis')
        strona.wait_for_selector('.wiersz[data-id="z1"]')
        assert (
            strona.inner_text("#pasek-odczytu")
            == "Brak połączenia z vps od 10:42, pokazuję ostatni odczyt"
        )
        assert "blad" in (strona.get_attribute("#pasek-odczytu", "class") or "")
        assert "k-brak" in (strona.get_attribute("#kropka-maszyny", "class") or "")

        _wybierz(strona, "mac")
        strona.wait_for_selector('.wiersz[data-id="m1"]')
        assert re.fullmatch(r"Odczyt sprzed 4[01] s", strona.inner_text("#pasek-odczytu"))
        assert "blad" not in (strona.get_attribute("#pasek-odczytu", "class") or "")
        assert udawany_ssh.wywolania() == []
    finally:
        strona.close()


def test_S42_zaktualizuj_pokazuje_postep_a_usun_z_panelu_pyta(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S42: starsza wersja ma »Zaktualizuj« z postępem; »Usuń z panelu« pyta o potwierdzenie."""
    zdalny = przygotuj_zdalny(udawany_ssh, "vps")
    wstaw_komputer(baza, "vps", "vps", commit="1111111", ostatni_odczyt=TERAZ.isoformat())
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    strona = otworz_z_klientem(przegladarka, klient)
    n = napisy()
    try:
        _otworz_liste(strona)
        vps = strona.locator('.komputer-poz[data-komputer="vps"]')
        assert "k-starszy" in (vps.locator(".kropka").get_attribute("class") or "")
        assert "starsza wersja (1111111, tutaj 936404c)" in vps.inner_text()
        strona.click('[data-zaktualizuj="vps"]')
        strona.wait_for_selector("#postep-komputera li.gotowe", timeout=DLUGO_MS)
        postep = strona.inner_text("#postep-komputera")
        assert "Na komputerze »vps« jest" in postep
        assert "Komputer »vps« zaktualizowany do 936404c." in postep
        assert len(zdalny.uv()) == 1
        strona.click("#komputer-zamknij")

        _otworz_liste(strona)
        strona.wait_for_selector('[data-zaktualizuj="vps"]', state="detached")
        assert "k-polaczony" in (vps.locator(".kropka").get_attribute("class") or "")

        strona.click('[data-usun-komputer="vps"]')
        strona.wait_for_selector("#usun-komputer-potwierdz")
        assert n["komputer_usun_opis"] in strona.inner_text("#tlo-komputer")
        strona.click("#komputer-zamknij")
        _otworz_liste(strona)
        assert _nazwy_na_liscie(strona)[1:] == ["vps"]

        strona.click('[data-usun-komputer="vps"]')
        strona.click("#usun-komputer-potwierdz")
        strona.wait_for_selector("#tlo-komputer.otwarte", state="detached")
        assert strona.inner_text("#komunikat") == "Komputer »vps« usunięty z panelu."
        _otworz_liste(strona)
        assert len(_nazwy_na_liscie(strona)) == 1
    finally:
        strona.close()
