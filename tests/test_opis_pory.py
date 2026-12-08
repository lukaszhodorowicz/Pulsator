"""Testy opisu pory w języku panelu (S8): każde źródło po polsku i po angielsku, baza po polsku."""

import json
from datetime import timedelta
from pathlib import Path

import pytest

from pulsator.baza import Baza
from pulsator.harmonogram.pora import Pora as PoraHarmonogramu
from pulsator.model import Automat
from pulsator.opis_pory import opis_w_jezyku
from pulsator.pora import kiedy_do_panelu, rozbierz_pore
from pulsator.widok import stan_panelu
from pulsator.zdalne.komputery import lista_komputerow, stan_z_migawki
from pulsator.zrodla.launchd_harmonogram import opis_harmonogramu
from tests.conftest import TERAZ
from tests.przegladarka import automat as automat_stanu
from tests.przegladarka import udawany_stan
from tests.test_cron_zrodlo import zrodlo as zrodlo_cron
from tests.test_zdalne_api import wstaw_komputer
from tests.test_zrodlo_windows import wydruk_en, wydruk_pl
from tests.test_zrodlo_windows import zrodlo as zrodlo_windows

ZAKAZANE_PO_ANGIELSKU = ("co ", "codziennie", "pn", "godz.")


def _automat(zrodlo: str, opis: str) -> Automat:
    return Automat(
        id=f"{zrodlo}:x",
        maszyna="m",
        zrodlo=zrodlo,  # type: ignore[arg-type]
        nazwa="n",
        polecenie="x",
        harmonogram_slowami=opis,
    )


def _po_angielsku_i_po_polsku(a: Automat, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    monkeypatch.setenv("PULSATOR_LANG", "en")
    en = kiedy_do_panelu(a)
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    return en, kiedy_do_panelu(a)


@pytest.mark.parametrize(
    ("pl", "en"),
    [
        ("co 15 min", "every 15 min"),
        ("co minutę", "every minute"),
        ("codziennie 03:00", "daily 03:00"),
        ("co godzinę", "hourly"),
        ("co 2 godziny", "every 2 hours"),
        ("co 5 godzin", "every 5 hours"),
        ("w niedziele 05:30", "on Sundays at 05:30"),
        ("w dni robocze 07:00", "on weekdays at 07:00"),
        ("1. dnia miesiąca 09:00", "day 1 of the month at 09:00"),
        ("1, 15 i 28 maja o 7:00", "May 1, 15 and 28 at 7:00"),
        ("przy starcie", "at startup"),
        ("wg crona: 0 0-12 * * *", "cron: 0 0-12 * * *"),
    ],
)
def test_S8_cron_opis_w_obu_jezykach(pl: str, en: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _po_angielsku_i_po_polsku(_automat("cron", pl), monkeypatch) == (en, pl)
    assert opis_w_jezyku(en, "pl") == pl


def test_S8_cron_zbieracz_zapisuje_opis_po_polsku_takze_w_panelu_po_angielsku(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opis w bazie nie zależy od języka zbierania, więc przełącznik języka działa od razu."""
    monkeypatch.setenv("PULSATOR_LANG", "en")
    kiedy = {a.nazwa: a.harmonogram_slowami for a in zrodlo_cron()[0].automaty()}
    assert kiedy["pobierz-ustawienia"] == "co 15 min"
    assert kiedy["Nocna kopia"] == "codziennie 03:15"
    nocna = _automat("cron", kiedy["Nocna kopia"])
    assert _po_angielsku_i_po_polsku(nocna, monkeypatch) == ("daily 03:15", "codziennie 03:15")


@pytest.mark.parametrize(
    ("dane", "pl", "en"),
    [
        ({"interwal": 900}, "co 15 min", "every 15 min"),
        ({"interwal": 60}, "co minutę", "every minute"),
        ({"interwal": 7200}, "co 2 godz.", "every 2 h"),
        ({"interwal": 3600}, "co godzinę", "hourly"),
        ({"interwal": 86400}, "codziennie", "daily"),
        ({"interwal": 172800}, "co 2 dni", "every 2 days"),
        ({"interwal": 1}, "co sekundę", "every second"),
        ({"interwal": 45}, "co 45 s", "every 45 s"),
        ({"kalendarz": {"Hour": 3, "Minute": 0}}, "codziennie 03:00", "daily 03:00"),
        ({"kalendarz": {"Weekday": 1, "Hour": 7, "Minute": 0}}, "poniedziałek 07:00", None),
        ({"kalendarz": {"Minute": 15}}, "co godzinę (:15)", "hourly (:15)"),
        (
            {"kalendarz": [{"Weekday": d, "Hour": 7, "Minute": 0} for d in (1, 3)]},
            "pn, śr 07:00",
            "Mon, Wed 07:00",
        ),
        (
            {"kalendarz": [{"Weekday": d, "Hour": 9, "Minute": 0} for d in range(1, 6)]},
            "pn-pt 09:00",
            "Mon-Fri 09:00",
        ),
        ({"kalendarz": {"Month": 5, "Hour": 3, "Minute": 0}}, "w maju, codziennie 03:00", None),
        ({"kalendarz": {"Day": 11, "Hour": 7, "Minute": 0}}, "11. dnia miesiąca 07:00", None),
        (
            {"kalendarz": {"Day": 5}},
            "5. dnia miesiąca co minutę",
            "day 5 of the month every minute",
        ),
        ({"kalendarz": {"Day": 15, "Month": 3, "Weekday": 3, "Hour": 7, "Minute": 0}}, None, None),
        (
            {"ciagly": True, "przy_logowaniu": True},
            "ciągły, przy logowaniu",
            "continuous, at login",
        ),
        ({"interwal": 900, "przy_logowaniu": True}, "co 15 min, przy logowaniu", None),
        ({"przy_logowaniu": True}, "przy logowaniu", "at login"),
    ],
)
def test_S8_launchd_opis_w_obu_jezykach(
    dane: dict[str, object], pl: str | None, en: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Baza dostaje polski opis; panel po angielsku składa go z napisów en.json."""
    w_bazie = opis_harmonogramu(**dane)  # type: ignore[arg-type]
    po_angielsku = opis_harmonogramu(**dane, jezyk="en")  # type: ignore[arg-type]
    if pl is not None:
        assert w_bazie == pl
    if en is not None:
        assert po_angielsku == en
    a = _automat("launchd", w_bazie)
    assert _po_angielsku_i_po_polsku(a, monkeypatch) == (po_angielsku, w_bazie)
    assert not any(s in po_angielsku for s in ZAKAZANE_PO_ANGIELSKU), po_angielsku


def test_S8_launchd_po_angielsku_ma_angielskie_dni_i_miesiace() -> None:
    assert opis_harmonogramu(kalendarz={"Weekday": 1, "Hour": 7, "Minute": 0}, jezyk="en") == (
        "Monday 07:00"
    )
    kal = {"Day": 15, "Month": 3, "Weekday": 3, "Hour": 7, "Minute": 0}
    assert opis_harmonogramu(kalendarz=kal, jezyk="en") == "15.03 (Wednesday) 07:00"
    kal = {"Month": 5, "Hour": 3, "Minute": 0}
    assert opis_harmonogramu(kalendarz=kal, jezyk="en") == "in May, daily 03:00"


def test_S8_harmonogram_windows_typ_w_jezyku_panelu(monkeypatch: pytest.MonkeyPatch) -> None:
    """Typ wyzwalacza z schtasks idzie w języku panelu; godzina zostaje w formacie systemu."""
    (polski, _) = zrodlo_windows(wydruk_pl(), uzytkownik="PC\\żaneta").automaty()
    assert polski.harmonogram_slowami == "Codziennie 08:00:00"
    assert _po_angielsku_i_po_polsku(polski, monkeypatch) == (
        "Daily 08:00:00",
        "Codziennie 08:00:00",
    )
    angielski = zrodlo_windows(wydruk_en()).automaty()[0]
    assert _po_angielsku_i_po_polsku(angielski, monkeypatch) == (
        "Daily 8:00:00 AM",
        "Codziennie 8:00:00 AM",
    )
    dwa = _automat("harmonogram", "Co tydzień 09:00:00; Przy logowaniu")
    assert _po_angielsku_i_po_polsku(dwa, monkeypatch) == (
        "Weekly 09:00:00; At logon time",
        "Co tydzień 09:00:00; Przy logowaniu",
    )


def test_S8_systemd_bez_opisu_pory_w_obu_jezykach(monkeypatch: pytest.MonkeyPatch) -> None:
    """Timer systemd nie ma opisu pory (panel pokazuje następny termin): pusty w obu językach."""
    assert _po_angielsku_i_po_polsku(_automat("systemd", ""), monkeypatch) == ("", "")


def test_S8_automat_ze_skilla_opis_w_obu_jezykach_a_w_bazie_po_polsku(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PULSATOR_LANG", "en")
    co = rozbierz_pore({"tryb": "co", "co": 15, "jednostka": "min"})
    dzien = rozbierz_pore({"tryb": "dzien", "godzina": "03:00"})
    assert (co.slowami, dzien.slowami) == ("co 15 min", "codziennie 03:00")
    assert PoraHarmonogramu.z_opisu(co.slowami).na_cron() == "*/15 * * * *"
    for pora, en in ((co, "every 15 min"), (dzien, "daily 03:00")):
        a = _automat("pulsator", pora.slowami)
        assert _po_angielsku_i_po_polsku(a, monkeypatch) == (en, pora.slowami)
    stary = _automat("pulsator", "co 4 godz.")
    assert _po_angielsku_i_po_polsku(stary, monkeypatch) == ("every 4 hours", "co 4 godziny")
    stary = _automat("pulsator", "w dni: pn, wt, śr, cz, pt o 08:05")
    assert _po_angielsku_i_po_polsku(stary, monkeypatch) == (
        "on weekdays at 08:05",
        "w dni robocze 08:05",
    )


def test_S8_stary_wiersz_bazy_po_angielsku_w_panelu_po_polsku(
    baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wiersze zapisane dawniej po angielsku panel przekłada bez migracji i bez utraty danych."""
    baza.zapisz_automat(_automat("cron", "every 15 min"))
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    (wiersz,) = stan_panelu(baza, TERAZ)["automaty"]
    assert wiersz["kiedy"] == "co 15 min"
    assert baza.automaty()[0].harmonogram_slowami == "every 15 min"


def test_S8_migawka_zdalnego_komputera_w_jezyku_panelu(
    baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Migawka z drugiego komputera (format wymiany bez zmian) dostaje opis w języku panelu."""
    stan = udawany_stan(
        automat_stanu("a", "Kopie", "dziala", kiedy="codziennie 03:00"),
        automat_stanu("b", "Raporty", "dziala", kiedy="pn 07:00"),
    )
    stan["schowane"] = [{"id": "c", "kiedy": "co 2 godz."}]
    migawka = json.dumps(stan)
    wstaw_komputer(baza, "vps", "vps", ostatni_odczyt=TERAZ.isoformat(), migawka_stanu=migawka)
    (komputer,) = lista_komputerow(baza)
    monkeypatch.setenv("PULSATOR_LANG", "en")
    dane = stan_z_migawki(komputer, TERAZ + timedelta(seconds=5))
    assert [a["kiedy"] for a in dane["automaty"]] == ["daily 03:00", "Mon 07:00"]
    assert dane["schowane"][0]["kiedy"] == "every 2 h"
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    dane = stan_z_migawki(komputer, TERAZ)
    assert [a["kiedy"] for a in dane["automaty"]] == ["codziennie 03:00", "pn 07:00"]
    assert lista_komputerow(baza)[0].migawka_stanu == migawka


def test_nieznany_opis_zostaje_bez_zmian() -> None:
    assert opis_w_jezyku("raz na ruski rok", "en") == "raz na ruski rok"
    assert opis_w_jezyku("co 15 min; coś innego", "en") == "every 15 min; coś innego"


def test_napisy_opisu_pory_sa_w_obu_plikach() -> None:
    katalog = Path(__file__).parent.parent / "pulsator" / "napisy"
    pl = json.loads((katalog / "pl.json").read_text(encoding="utf-8"))
    en = json.loads((katalog / "en.json").read_text(encoding="utf-8"))
    kiedy = {k for k in pl if k.startswith("kiedy_")}
    assert kiedy == {k for k in en if k.startswith("kiedy_")}
    assert [en[f"kiedy_skrot_{d}"] for d in (1, 2, 3, 4, 5, 6, 0)] == [
        "Mon",
        "Tue",
        "Wed",
        "Thu",
        "Fri",
        "Sat",
        "Sun",
    ]
