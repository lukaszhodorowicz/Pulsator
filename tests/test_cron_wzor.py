"""Testy wzoru crona: pola z */5, listami, zakresami i dniem tygodnia, terminy i opis słowami."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from pulsator.zrodla.wzor_crona import BladWzoru, WzorCrona

WAW = ZoneInfo("Europe/Warsaw")


def lok(*a: int) -> datetime:
    return datetime(*a, tzinfo=WAW)  # type: ignore[misc]


def test_pola_z_krokiem_lista_i_zakresem() -> None:
    w = WzorCrona.z_tekstu("*/20 8-10,14 1,15 */3 mon-fri")
    assert w.minuty == {0, 20, 40}
    assert w.godziny == {8, 9, 10, 14}
    assert w.dni == {1, 15}
    assert w.miesiace == {1, 4, 7, 10}
    assert w.dni_tygodnia == {1, 2, 3, 4, 5}


def test_zakres_z_krokiem_i_niedziela_jako_siedem() -> None:
    w = WzorCrona.z_tekstu("10-30/10 0 * jan,dec 5-7")
    assert w.minuty == {10, 20, 30}
    assert w.miesiace == {1, 12}
    assert w.dni_tygodnia == {5, 6, 0}


@pytest.mark.parametrize("tekst", ["* * *", "61 * * * *", "*/0 * * * *", "a * * * *", "@co"])
def test_bledny_wzor(tekst: str) -> None:
    with pytest.raises(BladWzoru):
        WzorCrona.z_tekstu(tekst)


def test_nastepny_co_piec_minut() -> None:
    w = WzorCrona.z_tekstu("*/5 * * * *")
    assert w.nastepny(lok(2026, 12, 6, 12, 3, 10), WAW) == lok(2026, 12, 6, 12, 5)
    assert w.nastepny(lok(2026, 12, 6, 12, 5), WAW) == lok(2026, 12, 6, 12, 10)
    assert w.poprzedni(lok(2026, 12, 6, 12, 3, 10), WAW) == lok(2026, 12, 6, 12, 0)
    assert w.poprzedni(lok(2026, 12, 6, 12, 5), WAW) == lok(2026, 12, 6, 12, 5)


def test_terminy_w_strefie_komputera_a_nie_utc() -> None:
    w = WzorCrona.z_tekstu("15 3 * * *")
    teraz_utc = datetime(2026, 12, 6, 11, 0, tzinfo=ZoneInfo("UTC"))
    nastepny = w.nastepny(teraz_utc, WAW)
    assert nastepny == lok(2026, 12, 7, 3, 15)
    assert nastepny is not None and nastepny.utcoffset() == WAW.utcoffset(nastepny)
    assert w.poprzedni(teraz_utc, WAW) == lok(2026, 12, 6, 3, 15)


def test_dzien_tygodnia_przez_nowy_rok() -> None:
    w = WzorCrona.z_tekstu("30 5 * * 0")
    assert w.nastepny(lok(2026, 12, 27, 6, 0), WAW) == lok(2027, 1, 3, 5, 30)
    assert w.poprzedni(lok(2026, 12, 27, 5, 29), WAW) == lok(2026, 12, 20, 5, 30)


def test_dzien_miesiaca_lub_dzien_tygodnia_gdy_oba_podane() -> None:
    w = WzorCrona.z_tekstu("0 9 13 * fri")
    # 2026-12-11 to piątek, 13 grudnia niedziela: oba pasują osobno
    assert w.nastepny(lok(2026, 12, 6, 12, 0), WAW) == lok(2026, 12, 11, 9, 0)
    assert w.nastepny(lok(2026, 12, 11, 9, 0), WAW) == lok(2026, 12, 13, 9, 0)


def test_dzien_tygodnia_z_gwiazdka_w_dniu_miesiaca_to_i() -> None:
    w = WzorCrona.z_tekstu("0 9 */2 * mon")
    # poniedziałki w nieparzyste dni: 2026-12-07 tak, 2026-12-14 nie, 2026-12-21 tak
    assert w.nastepny(lok(2026, 12, 7, 10, 0), WAW) == lok(2026, 12, 21, 9, 0)


def test_29_lutego() -> None:
    w = WzorCrona.z_tekstu("0 0 29 2 *")
    assert w.nastepny(lok(2026, 12, 6, 0, 0), WAW) == lok(2028, 2, 29, 0, 0)


def test_przy_starcie_nie_ma_terminu() -> None:
    w = WzorCrona.z_tekstu("@reboot")
    assert w.nastepny(lok(2026, 12, 6, 0, 0), WAW) is None
    assert w.poprzedni(lok(2026, 12, 6, 0, 0), WAW) is None


def test_skroty() -> None:
    assert WzorCrona.z_tekstu("@daily").nastepny(lok(2026, 12, 6, 1), WAW) == lok(2026, 12, 7)
    assert WzorCrona.z_tekstu("@hourly").nastepny(lok(2026, 12, 6, 1), WAW) == lok(2026, 12, 6, 2)


@pytest.mark.parametrize(
    ("tekst", "slowami"),
    [
        ("* * * * *", "co minutę"),
        ("*/15 * * * *", "co 15 min"),
        ("0,30 * * * *", "co 30 min"),
        ("5 * * * *", "co godzinę"),
        ("0 */6 * * *", "co 6 godzin"),
        ("0 */2 * * *", "co 2 godziny"),
        ("0 */22 * * *", "co 22 godziny"),
        ("0 */12 * * *", "co 12 godzin"),
        ("3-59/10 * * * *", "co 10 min od 3. minuty"),
        ("2,7,12,17,22,27,32,37,42,47,52,57 * * * *", "co 5 min od 2. minuty"),
        ("1-59/2 * * * *", "co 2 min od 1. minuty"),
        ("40 * * * *", "co godzinę"),
        ("15 3 * * *", "codziennie 03:15"),
        ("0 9,15,18 * * *", "codziennie 09:00, 15:00, 18:00"),
        ("30 5 * * 0", "w niedziele 05:30"),
        ("30 5 * * 7", "w niedziele 05:30"),
        ("0 9 * * sat", "w soboty 09:00"),
        ("0 8 * * 1-5", "w dni robocze 08:00"),
        ("0 8 * * 1,3", "w poniedziałki, w środy 08:00"),
        ("13 6 1 * *", "1. dnia miesiąca 06:13"),
        ("@reboot", "przy starcie"),
        ("7 1-3 * * *", "codziennie 01:07, 02:07, 03:07"),
        ("*/20 8-10 * * *", "wg crona: */20 8-10 * * *"),
        ("0 8 1 6 *", "1 czerwca o 8:00"),
    ],
)
def test_harmonogram_slowami(tekst: str, slowami: str) -> None:
    assert WzorCrona.z_tekstu(tekst).slowami() == slowami


@pytest.mark.parametrize(
    ("tekst", "slowami"),
    [
        ("0 7 11 12 *", "11 grudnia o 7:00"),
        ("0 7 1,15 12 *", "1 i 15 grudnia o 7:00"),
        ("30 6 1,10,20 dec *", "1, 10 i 20 grudnia o 6:30"),
        ("0 7 * 12 *", "codziennie w grudniu o 7:00"),
        ("0 7 * 12 1", "w poniedziałki w grudniu o 7:00"),
        ("0 7 * 9 1-5", "w dni robocze we wrześniu o 7:00"),
        ("0 7,19 11 12 *", "11 grudnia o 7:00, 19:00"),
        ("@yearly", "1 stycznia o 0:00"),
    ],
)
def test_pora_slowami_z_dniem_i_miesiacem(tekst: str, slowami: str) -> None:
    assert WzorCrona.z_tekstu(tekst).slowami() == slowami


@pytest.mark.parametrize(
    "tekst",
    [
        "0 7 11 1,12 *",
        "0 7 11 12 mon",
        "0 7 */2 12 *",
        "0 7 * 12 */2",
        "0 7 1-5 12 *",
        "*/20 8-10 11 12 *",
        "0 8 1,15 * *",
    ],
)
def test_wzor_bez_opisu_pokazany_jako_wg_crona(tekst: str) -> None:
    assert WzorCrona.z_tekstu(tekst).slowami() == f"wg crona: {tekst}"
