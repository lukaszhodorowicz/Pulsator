"""Test przeglądarki: przycisk »Śledź wszystkie nieśledzone (N)«, okno i plakietki (S45)."""

from typing import Any

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.sledzenie import KATALOG_KOPII
from pulsator.sterowanie.cron import DOPISEK
from tests.przegladarka import otworz_z_klientem
from tests.test_sledzenie import PROGRAM, UdawanyCrontab
from tests.test_sledzenie_zbiorcze import CRONTAB, ZWYKLE, ident, klient_panelu, przygotuj, wstaw

PLAKIETKA = '.wiersz[data-id="{}"] .znak.sledzony'


def test_S45_przycisk_z_liczba_okno_z_nazwami_i_plakietki_po_potwierdzeniu(
    przegladarka: Any, baza: Baza
) -> None:
    """S45: przycisk z liczbą, okno z listą nazw i kopią; po potwierdzeniu znika, są plakietki."""
    schowany_wiersz = "5 5 * * * /bin/schowany.sh"
    polecenia, zwykle, wstrzymany = przygotuj(baza, CRONTAB + schowany_wiersz + "\n")
    wstaw(baza, schowany_wiersz, "Schowany", schowany=True)
    n = napisy()
    s = otworz_z_klientem(przegladarka, klient_panelu(baza, polecenia))
    try:
        s.wait_for_selector("#sledz-wszystkie")
        # 3 zwykłe i 1 wstrzymany; śledzony i schowany się nie liczą
        assert s.inner_text("#sledz-wszystkie") == n["sledz_wszystkie_przycisk"].format(n=4)
        assert s.locator(PLAKIETKA.format("cron:faktury")).count() == 1
        assert s.locator(".znak.sledzony").count() == 1

        s.click("#sledz-wszystkie")
        s.wait_for_selector("#sledz-wszystkie-potwierdz")
        nazwy = s.locator("#sledz-wszystkie-lista li").all_inner_texts()
        assert nazwy == ["Raport", "Zwykły 1", "Zwykły 2", "Zwykły 3"]
        katalog = str(baza.sciezka.parent / KATALOG_KOPII)
        assert s.inner_text("#sledz-wszystkie-kopia") == n["sledz_wszystkie_kopia"].format(
            katalog=katalog
        )
        assert s.inner_text("#sledz-wszystkie-potwierdz") == n["sledz_wszystkie_potwierdz"]
        assert s.inner_text("#sledz-wszystkie-anuluj") == n["sledz_wszystkie_anuluj"]

        # »Anuluj« zamyka okno i niczego nie zmienia (zasada 6)
        s.click("#sledz-wszystkie-anuluj")
        s.wait_for_selector("#tlo-sledzenie", state="hidden")
        assert polecenia.crontab == CRONTAB + schowany_wiersz + "\n"

        s.click("#sledz-wszystkie")
        s.wait_for_selector("#sledz-wszystkie-potwierdz")
        s.click("#sledz-wszystkie-potwierdz")
        s.wait_for_selector("#tlo-sledzenie", state="hidden")
        s.wait_for_selector("#sledz-wszystkie", state="detached")
        assert s.inner_text("#komunikat") == n["sledz_wszystkie_wynik_2_4"].format(n=4)
        for automat_id in (*zwykle, wstrzymany):
            plakietka = s.locator(PLAKIETKA.format(automat_id))
            assert plakietka.count() == 1
            assert plakietka.inner_text() == n["sledzony_znak"]
        assert polecenia.wywolania.count(["crontab", "-"]) == 1
        assert schowany_wiersz in polecenia.crontab  # schowany automat zostaje bez zmian
    finally:
        s.close()


def test_S45_pominiety_z_powodem_w_oknie_i_w_wyniku(przegladarka: Any, baza: Baza) -> None:
    """S45: wstrzymany bez wiersza jest w oknie jako pominięty z powodem, także po zmianie."""
    bez_wstrzymanego = CRONTAB.replace(f"#30 6 * * * /bin/raport.sh  # Raport{DOPISEK}\n", "")
    polecenia, zwykle, _ = przygotuj(baza, bez_wstrzymanego)
    n = napisy()
    s = otworz_z_klientem(przegladarka, klient_panelu(baza, polecenia))
    try:
        s.click("#sledz-wszystkie")
        s.wait_for_selector("#sledz-wszystkie-potwierdz")
        assert len(s.locator("#sledz-wszystkie-lista li").all_inner_texts()) == 3
        pominiety = s.inner_text("#sledz-wszystkie-pominiete li")
        assert "Raport" in pominiety and n["sledz_wstrzymany_bez_wiersza"] in pominiety

        s.click("#sledz-wszystkie-potwierdz")
        s.wait_for_selector("#sledz-wszystkie-wynik")
        assert s.inner_text("#sledz-wszystkie-wynik") == n["sledz_wszystkie_wynik_2_4"].format(n=3)
        assert n["sledz_wstrzymany_bez_wiersza"] in s.inner_text("#sledz-wszystkie-pominiete")
        assert s.locator("#sledz-wszystkie-potwierdz").count() == 0
        s.click("#sledz-wszystkie-anuluj")
        s.wait_for_selector("#tlo-sledzenie", state="hidden")
        for automat_id in zwykle:
            s.wait_for_selector(PLAKIETKA.format(automat_id))
        # pominięty dalej jest nieśledzony, więc przycisk zostaje z liczbą 1
        assert s.inner_text("#sledz-wszystkie") == n["sledz_wszystkie_przycisk"].format(n=1)
    finally:
        s.close()


def test_S45_bez_niesledzonych_z_crona_przycisku_nie_ma(przegladarka: Any, baza: Baza) -> None:
    """S45: sam launchd (Mac), śledzony cron i schowany nieśledzony cron: N = 0, bez przycisku."""
    polecenia = UdawanyCrontab(f"0 9 1 * * {PROGRAM} uruchom cron:faktury\n", baza.sciezka.parent)
    baza.zapisz_automat(
        Automat(id="launchd:a", maszyna="m", zrodlo="launchd", nazwa="Agent", polecenie="x")
    )
    wstaw(baza, f"0 9 1 * * {PROGRAM} uruchom cron:faktury", "Faktury", sledzony=True)
    wstaw(baza, ZWYKLE[0], "Schowany", schowany=True)
    s = otworz_z_klientem(przegladarka, klient_panelu(baza, polecenia))
    try:
        s.wait_for_selector('.wiersz[data-id="launchd:a"]')
        assert s.locator("#sledz-wszystkie").count() == 0
        assert s.is_hidden("#pasek-sledzenia")
        assert s.locator(PLAKIETKA.format("launchd:a")).count() == 0
        assert ident(ZWYKLE[0]) not in s.inner_text("#grupy")
    finally:
        s.close()
