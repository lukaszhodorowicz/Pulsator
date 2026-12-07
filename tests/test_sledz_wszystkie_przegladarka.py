"""Test przeglądarki: przycisk »Śledź wszystkie (N)« w nagłówku, jedno kliknięcie i wynik (S45)."""

from typing import Any

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.sterowanie.cron import DOPISEK
from tests.przegladarka import otworz_z_klientem
from tests.test_sledzenie import PROGRAM, UdawanyCrontab
from tests.test_sledzenie_zbiorcze import CRONTAB, ZWYKLE, ident, klient_panelu, przygotuj, wstaw

PLAKIETKA = '.wiersz[data-id="{}"] .znak.sledzony'


def _nachodza(a: dict[str, float], b: dict[str, float]) -> bool:
    """Czy dwa prostokąty (getBoundingClientRect) nachodzą na siebie poza tolerancją 0,5 px."""
    if a["right"] <= b["left"] + 0.5 or b["right"] <= a["left"] + 0.5:
        return False
    return not (a["bottom"] <= b["top"] + 0.5 or b["bottom"] <= a["top"] + 0.5)


def test_S45_przycisk_w_naglowku_i_jedno_klikniecie_bez_okna(przegladarka: Any, baza: Baza) -> None:
    """S45: przycisk w header tuż przed #nowy, ta sama wysokość, jedno kliknięcie bez okna."""
    schowany_wiersz = "5 5 * * * /bin/schowany.sh"
    polecenia, zwykle, wstrzymany = przygotuj(baza, CRONTAB + schowany_wiersz + "\n")
    wstaw(baza, schowany_wiersz, "Schowany", schowany=True)
    n = napisy()
    s = otworz_z_klientem(przegladarka, klient_panelu(baza, polecenia))
    try:
        s.wait_for_selector("header #sledz-wszystkie")
        assert s.locator(".pasek-sledzenia").count() == 0
        # 3 zwykłe i 1 wstrzymany; śledzony i schowany się nie liczą
        assert s.inner_text("#sledz-wszystkie") == n["sledz_wszystkie_przycisk"].format(n=4)
        assert s.get_attribute("#sledz-wszystkie", "data-tip") == n["sledz_wszystkie_tip"].format(
            n=4
        )
        # Bezpośrednio przed #nowy w header i ta sama wysokość (różnica do 1 px)
        tuz_przed = s.evaluate(
            "() => {"
            " const b = document.getElementById('sledz-wszystkie');"
            " const nowy = document.getElementById('nowy');"
            " return b?.parentElement?.tagName === 'HEADER' && b.nextElementSibling === nowy;"
            "}"
        )
        assert tuz_przed
        wys_sledz = s.eval_on_selector("#sledz-wszystkie", "e => e.getBoundingClientRect().height")
        wys_nowy = s.eval_on_selector("#nowy", "e => e.getBoundingClientRect().height")
        assert abs(wys_sledz - wys_nowy) <= 1.0
        tlo_przycisku = s.eval_on_selector(
            "#sledz-wszystkie", "e => getComputedStyle(e).backgroundColor"
        )
        assert tlo_przycisku == "rgb(255, 255, 255)"
        assert s.locator(PLAKIETKA.format("cron:faktury")).count() == 1
        assert s.locator(".znak.sledzony").count() == 1
        # Bez kliknięcia crontab bez zmian (zasada 6)
        assert polecenia.wywolania.count(["crontab", "-"]) == 0

        # Śledzimy stan przycisku w trakcie żądania: wyłączony z napisem »Włączam…«
        s.evaluate(
            "() => {"
            " const b = document.getElementById('sledz-wszystkie');"
            " window.__stany = [];"
            " new MutationObserver(() => window.__stany.push([b.disabled, b.textContent]))"
            "  .observe(b, { attributes: true, childList: true, characterData: true });"
            "}"
        )

        # Jedno kliknięcie bez żadnego okna potwierdzenia
        s.click("#sledz-wszystkie")
        s.wait_for_selector("#sledz-wszystkie", state="detached")
        assert [True, n["sledz_wszystkie_trwa"]] in s.evaluate("() => window.__stany")
        assert s.locator("#tlo-sledzenie.otwarte").count() == 0
        assert s.is_hidden("#tlo-sledzenie")
        assert s.inner_text("#komunikat") == n["sledz_wszystkie_wynik_2_4"].format(n=4)
        for automat_id in (*zwykle, wstrzymany):
            plakietka = s.locator(PLAKIETKA.format(automat_id))
            assert plakietka.count() == 1
            assert plakietka.inner_text() == n["sledzony_znak"]
        assert polecenia.wywolania.count(["crontab", "-"]) == 1
        assert schowany_wiersz in polecenia.crontab  # schowany automat zostaje bez zmian
    finally:
        s.close()


def test_S45_pominiety_z_powodem_daje_komunikat_i_male_okno(przegladarka: Any, baza: Baza) -> None:
    """S45: gdy jednego automatu nie da się przepiąć, pojawia się komunikat i okno z powodem."""
    bez_wstrzymanego = CRONTAB.replace(f"#30 6 * * * /bin/raport.sh  # Raport{DOPISEK}\n", "")
    polecenia, zwykle, _ = przygotuj(baza, bez_wstrzymanego)
    n = napisy()
    s = otworz_z_klientem(przegladarka, klient_panelu(baza, polecenia))
    try:
        s.wait_for_selector("header #sledz-wszystkie")
        s.click("#sledz-wszystkie")
        s.wait_for_selector("#tlo-sledzenie.otwarte")
        assert s.inner_text("#komunikat") == n["sledz_wszystkie_wynik_2_4"].format(n=3)
        pominiety = s.inner_text("#sledz-wszystkie-pominiete li")
        assert "Raport" in pominiety and n["sledz_wstrzymany_bez_wiersza"] in pominiety
        assert s.inner_text("#sledz-wszystkie-zamknij") == n["sledz_wszystkie_zamknij"]
        assert s.locator("#sledz-wszystkie-potwierdz").count() == 0

        s.click("#sledz-wszystkie-zamknij")
        s.wait_for_selector("#tlo-sledzenie", state="hidden")
        for automat_id in zwykle:
            s.wait_for_selector(PLAKIETKA.format(automat_id))
        # Pominięty dalej jest nieśledzony, więc przycisk zostaje z liczbą 1
        assert s.inner_text("#sledz-wszystkie") == n["sledz_wszystkie_przycisk"].format(n=1)
    finally:
        s.close()


def test_S45_waski_ekran_390px_przyciski_naglowka_i_szukaj_nie_nachodza(
    przegladarka: Any, baza: Baza
) -> None:
    """S45: przy szerokości 390 px prostokąty przycisków nagłówka i szukania nie nachodzą."""
    polecenia, _, _ = przygotuj(baza)
    s = otworz_z_klientem(przegladarka, klient_panelu(baza, polecenia))
    try:
        s.set_viewport_size({"width": 390, "height": 844})
        s.wait_for_selector("header #sledz-wszystkie")
        s.wait_for_timeout(100)
        selektory = ["#przelacznik-komputerow", "#sledz-wszystkie", "#nowy", "#dzwonek", "#szukaj"]
        ramki = [
            (sel, s.eval_on_selector(sel, "e => e.getBoundingClientRect().toJSON()"))
            for sel in selektory
        ]
        for sel, r in ramki:
            assert r["left"] >= -0.5, f"{sel} wystaje w lewo: {r}"
            assert r["right"] <= 390.5, f"{sel} wystaje w prawo: {r}"
        for i, (sel_a, ra) in enumerate(ramki):
            for sel_b, rb in ramki[i + 1 :]:
                assert not _nachodza(ra, rb), f"{sel_a} i {sel_b} nachodzą: {ra} vs {rb}"
    finally:
        s.close()


def test_S45_bez_niesledzonych_z_crona_przycisku_nie_ma_w_naglowku(
    przegladarka: Any, baza: Baza
) -> None:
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
        assert s.locator("header #sledz-wszystkie").count() == 0
        assert s.locator("#sledz-wszystkie").count() == 0
        assert s.locator(".pasek-sledzenia").count() == 0
        assert s.locator(PLAKIETKA.format("launchd:a")).count() == 0
        assert ident(ZWYKLE[0]) not in s.inner_text("#grupy")
    finally:
        s.close()


def test_S45_dymek_znika_po_kliknieciu_sledz_wszystkie(przegladarka: Any, baza: Baza) -> None:
    """S45: najechanie na »Śledź wszystkie« pokazuje dymek; po kliknięciu i ruchu znika."""
    polecenia, _, _ = przygotuj(baza)
    n = napisy()
    s = otworz_z_klientem(przegladarka, klient_panelu(baza, polecenia))
    try:
        s.wait_for_selector("header #sledz-wszystkie")
        ramka = s.locator("#sledz-wszystkie").bounding_box()
        assert ramka is not None
        x = ramka["x"] + ramka["width"] / 2
        y = ramka["y"] + ramka["height"] / 2

        s.mouse.move(x, y)
        assert s.is_visible("#dymek")
        assert s.inner_text("#dymek") == n["sledz_wszystkie_tip"].format(n=4)

        s.click("#sledz-wszystkie")
        s.wait_for_selector("#sledz-wszystkie", state="detached")
        assert s.is_hidden("#dymek")

        s.mouse.move(x + 5, y)
        assert s.is_hidden("#dymek")
    finally:
        s.close()


def test_S45_dymek_znika_po_ruchu_gdy_element_zniknal_bez_klikniecia(
    przegladarka: Any, baza: Baza
) -> None:
    """S45: element z data-tip znika pod kursorem bez kliknięcia — ruch nad tłem chowa dymek."""
    polecenia, _, _ = przygotuj(baza)
    s = otworz_z_klientem(przegladarka, klient_panelu(baza, polecenia))
    try:
        s.wait_for_selector("header #sledz-wszystkie")
        ramka = s.locator("#sledz-wszystkie").bounding_box()
        assert ramka is not None
        x = ramka["x"] + ramka["width"] / 2
        y = ramka["y"] + ramka["height"] / 2

        s.mouse.move(x, y)
        assert s.is_visible("#dymek")

        s.evaluate("() => document.getElementById('sledz-wszystkie')?.remove()")
        s.mouse.move(x + 5, y)
        assert s.is_hidden("#dymek")
    finally:
        s.close()
