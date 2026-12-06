"""Testy w przeglądarce: napis następnego przebiegu i pusty pierścień > 24 godz. (S5, S7)."""

import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from pulsator import strefa
from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import nowy_dostep, zaloguj
from tests.przegladarka import ADRES, Strona, automat, udawany_stan

NIEDZIELA_1935 = datetime(2026, 12, 6, 19, 35, tzinfo=UTC)
WTOREK_1935 = datetime(2026, 12, 1, 19, 35, tzinfo=UTC)


def _otworz_na_chwile(
    przegladarka: Any, baza: Baza, teraz: datetime, stan: dict[str, Any] | None = None
) -> Strona:
    zegar = StalyZegar(teraz)
    klient = zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=zegar, dostep=nowy_dostep(zegar)))
    )
    strona = przegladarka.new_page(viewport={"width": 1400, "height": 1000}, timezone_id="Etc/UTC")

    def obsluz(route: Any) -> None:
        zap = route.request
        czesci = urlsplit(zap.url)
        sciezka = czesci.path + (f"?{czesci.query}" if czesci.query else "")
        if sciezka == "/api/stan" and stan is not None:
            route.fulfill(content_type="application/json", body=json.dumps(stan))
            return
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


def _luk_pierscienia(strona: Strona, aid: str) -> float:
    atrybut = (
        strona.locator(f'.wiersz[data-id="{aid}"] .pierscien svg circle')
        .nth(1)
        .get_attribute("stroke-dasharray")
    )
    assert atrybut is not None
    return float(atrybut.split()[0])


def test_S5_S7_napisy_i_pierscien_w_wierszu_i_szczegolach(
    przegladarka: Any, baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S5, S7: do 12 h »za N min/godz.«, dalej »jutro 18:55«, »w niedzielę 04:30«; >24h pusty."""
    monkeypatch.setattr(strefa, "strefa_komputera", lambda _t: "Etc/UTC")
    przypadki = [
        (
            "co30",
            "co 30 min",
            datetime(2026, 12, 6, 19, 30, tzinfo=UTC),
            datetime(2026, 12, 6, 20, 0, tzinfo=UTC),
            "za 25 min",
            True,
        ),
        (
            "za3h",
            "co 4 godz.",
            datetime(2026, 12, 6, 18, 35, tzinfo=UTC),
            datetime(2026, 12, 6, 22, 35, tzinfo=UTC),
            "za 3 godz.",
            True,
        ),
        (
            "sklep",
            "codziennie 18:55",
            datetime(2026, 12, 6, 18, 55, tzinfo=UTC),
            datetime(2026, 12, 7, 18, 55, tzinfo=UTC),
            "jutro 18:55",
            True,
        ),
        (
            "tydzien",
            "w niedziele 04:30",
            datetime(2026, 12, 6, 4, 30, tzinfo=UTC),
            datetime(2026, 12, 13, 4, 30, tzinfo=UTC),
            "w niedzielę 04:30",
            False,
        ),
        (
            "wtorek",
            "we wtorki 08:15",
            datetime(2026, 12, 1, 8, 15, tzinfo=UTC),
            datetime(2026, 12, 8, 8, 15, tzinfo=UTC),
            "we wtorek 08:15",
            False,
        ),
    ]
    for aid, kiedy, ost, nast, _, _ in przypadki:
        baza.zapisz_automat(
            Automat(
                id=aid,
                maszyna="m",
                zrodlo="cron",
                nazwa=aid,
                polecenie="x",
                harmonogram_slowami=kiedy,
                grupa="G",
            )
        )
        baza.dodaj_przebieg(Przebieg(automat_id=aid, start=ost, wynik="udany", czas_s=2.0))
        baza.zapisz_terminy(aid, [nast], NIEDZIELA_1935)

    strona = _otworz_na_chwile(przegladarka, baza, NIEDZIELA_1935)
    try:
        for aid, _, _, _, oczekiwany, ma_luk in przypadki:
            assert strona.inner_text(f'.wiersz[data-id="{aid}"] .pierscien') == oczekiwany
            assert (_luk_pierscienia(strona, aid) > 0) is ma_luk
            strona.click(f'.wiersz[data-id="{aid}"] .nazwa-a')
            strona.wait_for_selector("#szuflada.otwarta")
            assert oczekiwany in strona.inner_text("#szuflada")
            strona.click("#zamknij")
    finally:
        strona.close()


def test_S5_S7_daleka_data_pokazuje_dzien_i_miesiac_oraz_pusty_pierscien(
    przegladarka: Any, baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S5, S7: termin dalszy niż tydzień pokazuje np. »11 grudnia 07:00« w wierszu i szczegółach."""
    monkeypatch.setattr(strefa, "strefa_komputera", lambda _t: "Etc/UTC")
    baza.zapisz_automat(
        Automat(
            id="miesieczny",
            maszyna="m",
            zrodlo="cron",
            nazwa="Faktury",
            polecenie="x",
            harmonogram_slowami="11. dnia miesiąca 07:00",
            grupa="G",
        )
    )
    baza.dodaj_przebieg(
        Przebieg("miesieczny", datetime(2026, 11, 11, 7, 0, tzinfo=UTC), "udany", czas_s=2.0)
    )
    baza.zapisz_terminy("miesieczny", [datetime(2026, 12, 11, 7, 0, tzinfo=UTC)], WTOREK_1935)

    strona = _otworz_na_chwile(przegladarka, baza, WTOREK_1935)
    try:
        assert strona.inner_text('.wiersz[data-id="miesieczny"] .pierscien') == "11 grudnia 07:00"
        assert _luk_pierscienia(strona, "miesieczny") == 0.0
        strona.click('.wiersz[data-id="miesieczny"] .nazwa-a')
        strona.wait_for_selector("#szuflada.otwarta")
        assert "11 grudnia 07:00" in strona.inner_text("#szuflada")
    finally:
        strona.close()


def test_S5_pierwszy_dzien_roku_i_udawany_stan(
    przegladarka: Any, baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S5: termin w kolejnym roku (np. 1 stycznia) też formatuje się z polską nazwą miesiąca."""
    monkeypatch.setattr(strefa, "strefa_komputera", lambda _t: "Etc/UTC")
    stan = udawany_stan(
        automat(
            "roczny",
            "G",
            "dziala",
            ostatni={"t": datetime(2026, 1, 1, 9, 0, tzinfo=UTC).isoformat(), "wynik": "udany"},
            nastepny=datetime(2027, 1, 1, 9, 0, tzinfo=UTC).isoformat(),
        )
    )
    stan["teraz"] = NIEDZIELA_1935.isoformat()
    strona = _otworz_na_chwile(przegladarka, baza, NIEDZIELA_1935, stan=stan)
    try:
        assert strona.inner_text('.wiersz[data-id="roczny"] .pierscien') == "1 stycznia 09:00"
        assert _luk_pierscienia(strona, "roczny") == 0.0
    finally:
        strona.close()
