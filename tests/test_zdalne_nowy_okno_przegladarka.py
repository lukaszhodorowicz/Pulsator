"""Testy przeglądarkowe okna nowego automatu dla wybranego komputera zdalnego (S24, S25, S8)."""

import stat
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.przegladarka import ADRES, otworz_z_klientem
from tests.test_zdalne_api import wstaw_komputer
from tests.test_zdalne_nowy_automat import OBCY_CRON, _przygotuj_zdalny_crontab, _zapisz_skill
from tests.udawany_ssh import UdawanySsh


def test_S24_S25_S8_okno_nowego_dla_zdalnego_pokazuje_skille_tytul_i_zaklada_tam(
    przegladarka: Any,
    baza: Baza,
    tmp_path: Path,
    udawany_ssh: UdawanySsh,
) -> None:
    """S24, S25, S8: przy wybranym komputerze zdalnym okno ma jego nazwę, skille i zapisuje tam."""
    lokalne_claude = tmp_path / "lokalne_claude"
    _zapisz_skill(lokalne_claude, "lokalny-skill", "Skill z komputera głównego.")

    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    _zapisz_skill(home_vps / ".claude", "zdalny-skill", "Skill z komputera VPS.")
    crontab_vps = _przygotuj_zdalny_crontab(home_vps)
    wstaw_komputer(baza, "vps", "vps")

    lokalny_harmonogram = UdawanyHarmonogram()
    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        polecenia=udawany_ssh.polecenia,
        harmonogram=lokalny_harmonogram,
        katalog_claude=lokalne_claude,
        dostep=nowy_dostep(),
    )
    klient = zaloguj(TestClient(aplikacja))
    strona = otworz_z_klientem(przegladarka, klient)
    try:
        # 1. Dla komputera głównego: zwykły tytuł i lokalne skille
        strona.click("#nowy")
        strona.wait_for_selector("#tlo-okna.otwarte #tytul-okna")
        assert strona.inner_text("#tytul-okna") == napisy()["nowy_tytul"]
        assert "lokalny-skill" in strona.inner_text("#lista-skilli")
        assert "zdalny-skill" not in strona.inner_text("#lista-skilli")
        strona.click("#anuluj")
        strona.wait_for_selector("#tlo-okna.otwarte", state="detached")

        # 2. Dla wybranego komputera zdalnego: nazwa komputera w tytule i jego skille
        wyslane: list[str] = []
        strona.on("request", lambda z: wyslane.append(f"{z.method} {z.url.removeprefix(ADRES)}"))
        strona.evaluate("() => window.ustawWybranyKomputer('vps')")
        strona.click("#nowy")
        strona.wait_for_selector("#tlo-okna.otwarte #tytul-okna")

        tytul = strona.inner_text("#tytul-okna")
        assert "vps" in tytul
        assert tytul == napisy()["nowy_tytul_komputer"].format(komputer="vps")
        lista_skilli = strona.inner_text("#lista-skilli")
        assert "zdalny-skill" in lista_skilli
        assert "lokalny-skill" not in lista_skilli

        # Zapis zakłada automat na zdalnym (POST /api/automaty?komputer=vps), nie lokalnie
        strona.fill("#nowy-godz", "08:15")
        strona.click("#dodaj")
        strona.wait_for_selector("#tlo-okna.otwarte", state="detached")

        assert "GET /api/skille?komputer=vps" in wyslane
        assert "POST /api/automaty?komputer=vps" in wyslane
        assert lokalny_harmonogram.wywolania == []
        assert baza.automaty() == []

        tresc_crontaba = crontab_vps.read_text(encoding="utf-8")
        assert OBCY_CRON.strip() in tresc_crontaba
        assert "15 8 * * *" in tresc_crontaba
        assert "pulsator:" in tresc_crontaba

        zdalna_baza = Baza(dane_vps / "pulsator" / "pulsator.sqlite")
        try:
            automaty_vps = zdalna_baza.automaty()
            assert len(automaty_vps) == 1
            assert automaty_vps[0].skill == "zdalny-skill"
        finally:
            zdalna_baza.zamknij()
    finally:
        strona.close()


def test_S24_blad_ssh_przy_otwarciu_okna_nowego_pokazuje_komunikat(
    przegladarka: Any,
    baza: Baza,
    tmp_path: Path,
    udawany_ssh: UdawanySsh,
) -> None:
    """S24: błąd SSH przy pobieraniu skilli ze zdalnego pokazuje komunikat i nie otwiera okna."""
    home_vps, _ = udawany_ssh.dodaj_host("vps")
    skrypt = home_vps / ".local" / "bin" / "pulsator"
    skrypt.parent.mkdir(parents=True, exist_ok=True)
    skrypt.write_text("#!/bin/sh\necho 'No route to host' >&2\nexit 255\n", encoding="utf-8")
    skrypt.chmod(skrypt.stat().st_mode | stat.S_IXUSR)
    wstaw_komputer(baza, "vps", "vps")

    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        polecenia=udawany_ssh.polecenia,
        katalog_claude=tmp_path / "claude",
        dostep=nowy_dostep(),
    )
    strona = otworz_z_klientem(przegladarka, zaloguj(TestClient(aplikacja)))
    try:
        strona.evaluate("() => window.ustawWybranyKomputer('vps')")
        strona.click("#nowy")
        strona.wait_for_selector("#komunikat", state="visible")
        assert "No route to host" in strona.inner_text("#komunikat")
        assert strona.locator("#tlo-okna.otwarte").count() == 0
    finally:
        strona.close()
