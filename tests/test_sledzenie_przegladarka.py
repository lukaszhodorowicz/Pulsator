"""Testy plakietki śledzenia i »Przestań śledzić« w przeglądarce (S15, S16, S17)."""

from typing import Any
from urllib.parse import urlsplit

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.przegladarka import ADRES
from tests.test_sledzenie import PROGRAM, UdawanyCrontab

CRONTAB = (
    "SHELL=/bin/bash\n"
    "*/15 * * * * ~/bin/materialy.sh >> ~/materialy.log 2>&1  # Materiały\n"
    "0 8 * * * /bin/inny.sh\n"
)


def _zrodlo(polecenia: UdawanyCrontab) -> ZrodloCron:
    return ZrodloCron(polecenia, StalyZegar(TERAZ), maszyna="m", uzytkownik="u")


def _przygotuj(baza: Baza, crontab: str = CRONTAB) -> tuple[TestClient, UdawanyCrontab]:
    polecenia = UdawanyCrontab(crontab, baza.sciezka.parent / "kopie-crontaba")
    zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ)
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                zrodla=lambda: {"cron": _zrodlo(polecenia)},
                polecenia=polecenia,
                dostep=nowy_dostep(),
                program=PROGRAM,
            )
        )
    )
    return klient, polecenia


def _otworz_z_klientem(przegladarka: Any, klient: TestClient) -> Any:
    strona = przegladarka.new_page(viewport={"width": 1400, "height": 1000})

    def obsluz(route: Any) -> None:
        zap = route.request
        czesci = urlsplit(zap.url)
        sciezka = czesci.path + (f"?{czesci.query}" if czesci.query else "")
        odp = klient.request(
            zap.method,
            sciezka,
            content=zap.post_data_buffer,
            headers={"content-type": zap.headers.get("content-type", "")},
        )
        route.fulfill(
            status=odp.status_code,
            content_type=odp.headers.get("content-type", "text/plain"),
            body=odp.content,
        )

    strona.route(f"{ADRES}/**", obsluz)
    strona.goto(f"{ADRES}/")
    strona.wait_for_selector("#kafle .kafel")
    return strona


def test_S15_S17_niesledzony_cron_pokazuje_sledz_i_opis_a_pulsator_bez_plakietki(
    przegladarka: Any, baza: Baza
) -> None:
    """S15, S17: nieśledzony cron ma »Śledź wynik« z opisem; Pulsator bez plakietki crona."""
    klient, polecenia = _przygotuj(baza)
    cel = next(a for a in baza.automaty() if a.nazwa == "Materiały")
    baza.zapisz_automat(
        Automat(
            id="pulsator:p1",
            maszyna="m",
            zrodlo="pulsator",
            nazwa="Poranny raport",
            polecenie="pulsator uruchom pulsator:p1",
            harmonogram_slowami="codziennie 07:00",
            grupa="Raporty",
            sledzony=True,
        )
    )
    n = napisy()
    s = _otworz_z_klientem(przegladarka, klient)
    try:
        s.click(f'.wiersz[data-id="{cel.id}"] .nazwa-a')
        s.wait_for_selector("#szuflada.otwarta")
        assert s.inner_text('#szuflada [data-akcja="sledz"]') == n["przycisk_sledz"]
        assert n["sledz_opis"] in s.inner_text("#szuflada .sledzenie-opis")
        assert s.locator("#szuflada .plakietka-sledzony").count() == 0
        assert s.locator("#szuflada [data-przestan-sledzic]").count() == 0
        assert polecenia.crontab == CRONTAB

        s.click('.wiersz[data-id="pulsator:p1"] .nazwa-a')
        s.wait_for_function(
            "() => document.querySelector('#szuflada h3')?.textContent === 'Poranny raport'"
        )
        assert s.locator("#szuflada [data-akcja='sledz']").count() == 0
        assert s.locator("#szuflada .plakietka-sledzony").count() == 0
        assert s.locator("#szuflada [data-przestan-sledzic]").count() == 0
    finally:
        s.close()


def test_S16_S17_sledzony_cron_plakietka_i_przestan_sledzic_przywraca_crontab(
    przegladarka: Any, baza: Baza
) -> None:
    """S16, S17: śledzony cron ma plakietkę i »Przestań śledzić«; potwierdzenie cofa crontab."""
    klient, polecenia = _przygotuj(baza)
    cel = next(a for a in baza.automaty() if a.nazwa == "Materiały")
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200
    crontab_sledzony = polecenia.crontab
    assert f"{PROGRAM} uruchom {cel.id}" in crontab_sledzony

    n = napisy()
    s = _otworz_z_klientem(przegladarka, klient)
    try:
        s.click(f'.wiersz[data-id="{cel.id}"] .nazwa-a')
        s.wait_for_selector("#szuflada.otwarta .plakietka-sledzony")

        assert s.locator('#szuflada [data-akcja="sledz"]').count() == 0
        assert s.inner_text("#szuflada .plakietka-sledzony") == n["sledzony_plakietka"]
        assert s.get_attribute("#szuflada .plakietka-sledzony", "data-tip") == n["sledzony_tip"]
        assert s.inner_text("#szuflada [data-przestan-sledzic]") == n["przycisk_przestan_sledzic"]

        # Anulowanie okna potwierdzenia nie zmienia crontaba
        s.click("#szuflada [data-przestan-sledzic]")
        s.wait_for_selector("#tlo-usun.otwarte [role='dialog']")
        okno = s.inner_text("#tlo-usun")
        assert "Materiały" in okno
        assert n["przestan_sledzic_opis"] in okno
        s.click("#przestan-sledzic-anuluj")
        s.wait_for_selector("#tlo-usun", state="hidden")
        assert polecenia.crontab == crontab_sledzony

        # Potwierdzenie przywraca oryginalny wiersz crontaba i wraca »Śledź wynik«
        s.click("#szuflada [data-przestan-sledzic]")
        s.wait_for_selector("#tlo-usun.otwarte [role='dialog']")
        s.click("#przestan-sledzic-potwierdz")
        s.wait_for_selector("#tlo-usun", state="hidden")
        s.wait_for_selector('#szuflada [data-akcja="sledz"]')

        assert polecenia.crontab == CRONTAB
        z_bazy = baza.automat(cel.id)
        assert z_bazy is not None and z_bazy.sledzony is False
        assert s.inner_text('#szuflada [data-akcja="sledz"]') == n["przycisk_sledz"]
        assert n["sledz_opis"] in s.inner_text("#szuflada .sledzenie-opis")
        assert s.locator("#szuflada .plakietka-sledzony").count() == 0
        assert s.locator("#szuflada [data-przestan-sledzic]").count() == 0
    finally:
        s.close()


def test_S16_blad_api_przy_przestan_sledzic_pokazany_z_pl_json(
    przegladarka: Any, baza: Baza
) -> None:
    """S16: błąd z API przy wyłączaniu śledzenia jest pokazany słowami z pl.json."""
    crontab = "0 9 1 * * pulsator uruchom cron:faktury -- ~/faktury.sh\n"
    klient, polecenia = _przygotuj(baza, crontab=crontab)
    n = napisy()
    s = _otworz_z_klientem(przegladarka, klient)
    try:
        s.click('.wiersz[data-id="cron:faktury"] .nazwa-a')
        s.wait_for_selector("#szuflada.otwarta [data-przestan-sledzic]")
        s.click("#szuflada [data-przestan-sledzic]")
        s.wait_for_selector("#tlo-usun.otwarte [role='dialog']")
        s.click("#przestan-sledzic-potwierdz")
        s.wait_for_selector("#przestan-sledzic-blad:not([hidden])")

        assert n["brak_oryginalnego_wpisu"] in s.inner_text("#przestan-sledzic-blad")
        assert s.is_enabled("#przestan-sledzic-potwierdz")
        assert polecenia.crontab == crontab
    finally:
        s.close()
