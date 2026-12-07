"""Testy »Zaktualizuj« przy tym samym commicie, gdy usługa na tamtym komputerze nie działa (S47)."""

from typing import Any

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.zdalne.komputery import komputery_do_panelu
from pulsator.zdalne.odpytywacz import obieg_zdalnych
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, TESTOWA_WERSJA
from tests.przegladarka import otworz_z_klientem
from tests.test_komputer_dodaj import Glowny, glowny  # noqa: F401
from tests.test_komputery_panel_api import aplikacja_glownego, czekaj_na_koniec
from tests.test_zdalne_odpytywanie import uruchom_async
from tests.udawany_ssh import UdawanySsh
from tests.udawany_zdalny import przygotuj_zdalny

DLUGO_MS = 60000


def test_S47_zaktualizuj_przy_tym_samym_commicie_zaklada_niedzialajaca_usluge(
    glowny: Glowny,  # noqa: F811
) -> None:
    """S47: commit się zgadza, usługi tam nie ma: sama usługa od nowa, bez wgrywania pakietu."""
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps")[0] == 0
    zdalny.wylacz_usluge()
    przed = len(zdalny.system())
    kod, wydruk, blad = glowny.komputer("zaktualizuj", "vps")
    assert kod == 0, blad
    assert "nic nie zmieniam" not in wydruk
    assert "usługa Pulsatora tam nie działa; zakładam ją od nowa" in wydruk
    assert "pulsator zainstaluj --zdalny" in wydruk
    assert "Usługa Pulsatora na komputerze »vps« założona od nowa i działa." in wydruk
    assert not zdalny.usluga_wylaczona() and len(zdalny.system()) > przed
    assert len(zdalny.uv()) == 1 and len(glowny.polecenia.git) == 1
    (wpis,) = glowny.wpisy()
    assert wpis.ostatni_blad is None and '"usluga_dziala": true' in (wpis.migawka_stanu or "")

    kod, wydruk, _blad = glowny.komputer("zaktualizuj", "vps")
    assert kod == 0 and "nic nie zmieniam" in wydruk


def test_S47_przelacznik_ma_zaktualizuj_gdy_commit_sie_zgadza_a_usluga_nie_dziala(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S47: przycisk »Zaktualizuj« przy aktualnym komputerze bez usługi zakłada ją od nowa."""
    zdalny = przygotuj_zdalny(udawany_ssh, "vps")
    klient, polecenia = aplikacja_glownego(baza, udawany_ssh)
    praca = klient.post("/api/komputery", json={"adres": "vps"}).json()
    assert czekaj_na_koniec(klient, praca["praca"])["blad"] is None
    (vps,) = [k for k in komputery_do_panelu(baza, TERAZ, TESTOWA_WERSJA) if not k["glowny"]]
    assert vps["aktualny"] is True and vps["usluga_nie_dziala"] is False

    zdalny.wylacz_usluge()
    uruchom_async(obieg_zdalnych(baza, polecenia, StalyZegar(TERAZ)))
    (vps,) = [k for k in komputery_do_panelu(baza, TERAZ, TESTOWA_WERSJA) if not k["glowny"]]
    assert vps["aktualny"] is True and vps["usluga_nie_dziala"] is True

    strona = otworz_z_klientem(przegladarka, klient)
    n = napisy()
    try:
        strona.click("#przelacznik-komputerow")
        przycisk = strona.locator('[data-zaktualizuj="vps"]')
        przycisk.wait_for()
        assert przycisk.get_attribute("data-tip") == n["komputer_przycisk_napraw_tip"]
        przycisk.click()
        strona.wait_for_selector("#postep-komputera li.gotowe", timeout=DLUGO_MS)
        postep = strona.inner_text("#postep-komputera")
        assert "zakładam ją od nowa" in postep and "założona od nowa i działa" in postep
        assert not zdalny.usluga_wylaczona() and len(zdalny.uv()) == 1
        strona.click("#komputer-zamknij")
        strona.click("#przelacznik-komputerow")
        strona.wait_for_selector('[data-zaktualizuj="vps"]', state="detached")
    finally:
        strona.close()
