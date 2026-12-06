"""Testy opisu słownego i następnego terminu dla harmonogramów launchd."""

from datetime import UTC, datetime

from pulsator.zrodla.launchd_harmonogram import (
    nastepny_termin_interwalu,
    nastepny_termin_kalendarza,
    opis_harmonogramu,
)

# 2026-12-06 to niedziela
NIEDZIELA_11 = datetime(2026, 12, 6, 11, 0, tzinfo=UTC)


def test_opis_i_termin_start_interval() -> None:
    assert opis_harmonogramu(interwal=60) == "co minutę"
    assert opis_harmonogramu(interwal=300) == "co 5 min"
    assert opis_harmonogramu(interwal=3600) == "co godzinę"
    assert opis_harmonogramu(interwal=7200) == "co 2 godz."
    assert opis_harmonogramu(interwal=86400) == "codziennie"
    assert opis_harmonogramu(interwal=45) == "co 45 s"
    assert opis_harmonogramu(interwal=900, przy_logowaniu=True) == "co 15 min, przy logowaniu"

    assert nastepny_termin_interwalu(900, NIEDZIELA_11) == datetime(2026, 12, 6, 11, 15, tzinfo=UTC)
    ostatni = datetime(2026, 12, 6, 10, 55, tzinfo=UTC)
    assert nastepny_termin_interwalu(900, NIEDZIELA_11, ostatni) == datetime(
        2026, 12, 6, 11, 10, tzinfo=UTC
    )
    # Gdy od ostatniego przebiegu minęło kilka interwałów, przesuwa do przyszłego slotu
    stary = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
    assert nastepny_termin_interwalu(900, NIEDZIELA_11, stary) == datetime(
        2026, 12, 6, 11, 15, tzinfo=UTC
    )
    assert nastepny_termin_interwalu(0, NIEDZIELA_11) is None


def test_start_calendar_codziennie_i_co_godzine() -> None:
    codziennie = {"Hour": 14, "Minute": 30}
    assert opis_harmonogramu(kalendarz=codziennie) == "codziennie 14:30"
    assert nastepny_termin_kalendarza(codziennie, NIEDZIELA_11) == datetime(
        2026, 12, 6, 14, 30, tzinfo=UTC
    )

    minela = {"Hour": 8, "Minute": 15}
    assert nastepny_termin_kalendarza(minela, NIEDZIELA_11) == datetime(
        2026, 12, 7, 8, 15, tzinfo=UTC
    )

    co_godzine = {"Minute": 0}
    assert opis_harmonogramu(kalendarz=co_godzine) == "co godzinę"
    assert nastepny_termin_kalendarza(co_godzine, NIEDZIELA_11) == datetime(
        2026, 12, 6, 12, 0, tzinfo=UTC
    )

    co_godzine_15 = {"Minute": 15}
    assert opis_harmonogramu(kalendarz=co_godzine_15) == "co godzinę (:15)"
    assert nastepny_termin_kalendarza(co_godzine_15, NIEDZIELA_11) == datetime(
        2026, 12, 6, 11, 15, tzinfo=UTC
    )


def test_start_calendar_weekday_0_i_7_to_niedziela() -> None:
    nd_0 = {"Weekday": 0, "Hour": 5, "Minute": 30}
    nd_7 = {"Weekday": 7, "Hour": 5, "Minute": 30}
    assert opis_harmonogramu(kalendarz=nd_0) == "niedziela 05:30"
    assert opis_harmonogramu(kalendarz=nd_7) == "niedziela 05:30"
    # 2026-12-06 11:00 już po 05:30 -> następna niedziela 2026-12-13 05:30
    oczekiwany = datetime(2026, 12, 13, 5, 30, tzinfo=UTC)
    assert nastepny_termin_kalendarza(nd_0, NIEDZIELA_11) == oczekiwany
    assert nastepny_termin_kalendarza(nd_7, NIEDZIELA_11) == oczekiwany

    pon = {"Weekday": 1, "Hour": 9, "Minute": 0}
    assert opis_harmonogramu(kalendarz=pon) == "poniedziałek 09:00"
    assert nastepny_termin_kalendarza(pon, NIEDZIELA_11) == datetime(2026, 12, 7, 9, 0, tzinfo=UTC)


def test_start_calendar_dzien_miesiaca_i_rok_przestepny() -> None:
    pierwszy = {"Day": 1, "Hour": 6, "Minute": 17}
    assert opis_harmonogramu(kalendarz=pierwszy) == "1. dnia miesiąca 06:17"
    assert nastepny_termin_kalendarza(pierwszy, NIEDZIELA_11) == datetime(
        2027, 1, 1, 6, 17, tzinfo=UTC
    )

    luty_29 = {"Month": 2, "Day": 29, "Hour": 12, "Minute": 0}
    assert opis_harmonogramu(kalendarz=luty_29) == "29.02 12:00"
    assert nastepny_termin_kalendarza(luty_29, NIEDZIELA_11) == datetime(
        2028, 2, 29, 12, 0, tzinfo=UTC
    )

    niemozliwa = {"Month": 2, "Day": 30, "Hour": 12, "Minute": 0}
    assert nastepny_termin_kalendarza(niemozliwa, NIEDZIELA_11) is None


def test_start_calendar_lista_regul_i_brak_minute() -> None:
    dni_robocze = [{"Weekday": d, "Hour": 9, "Minute": 0} for d in range(1, 6)]
    assert opis_harmonogramu(kalendarz=dni_robocze) == "pn-pt 09:00"
    assert nastepny_termin_kalendarza(dni_robocze, NIEDZIELA_11) == datetime(
        2026, 12, 7, 9, 0, tzinfo=UTC
    )

    dwa_razy = [{"Hour": 8, "Minute": 0}, {"Hour": 20, "Minute": 0}]
    assert opis_harmonogramu(kalendarz=dwa_razy) == "codziennie 08:00; codziennie 20:00"
    assert nastepny_termin_kalendarza(dwa_razy, NIEDZIELA_11) == datetime(
        2026, 12, 6, 20, 0, tzinfo=UTC
    )

    # Pominięte Minute działa w launchd jako wildcard (każda minuta danej godziny)
    bez_minuty = {"Hour": 11}
    assert nastepny_termin_kalendarza(bez_minuty, NIEDZIELA_11) == datetime(
        2026, 12, 6, 11, 1, tzinfo=UTC
    )


def test_opis_ciagly_i_przy_logowaniu() -> None:
    assert opis_harmonogramu(ciagly=True) == "ciągły"
    assert opis_harmonogramu(ciagly=True, przy_logowaniu=True) == "ciągły, przy logowaniu"
    assert opis_harmonogramu(przy_logowaniu=True) == "przy logowaniu"
    assert opis_harmonogramu() == ""


def test_start_calendar_miesiac_bez_dnia() -> None:
    marzec_10 = {"Month": 3, "Hour": 10, "Minute": 0}
    assert opis_harmonogramu(kalendarz=marzec_10) == "w marcu, codziennie 10:00"
    assert nastepny_termin_kalendarza(marzec_10, NIEDZIELA_11) == datetime(
        2027, 3, 1, 10, 0, tzinfo=UTC
    )

    marzec_pon = {"Month": 3, "Weekday": 1, "Hour": 10, "Minute": 0}
    assert opis_harmonogramu(kalendarz=marzec_pon) == "w marcu, poniedziałek 10:00"
    assert nastepny_termin_kalendarza(marzec_pon, NIEDZIELA_11) == datetime(
        2027, 3, 1, 10, 0, tzinfo=UTC
    )

    wrzesien_co_godz = {"Month": 9, "Minute": 15}
    assert opis_harmonogramu(kalendarz=wrzesien_co_godz) == "we wrześniu, co godzinę (:15)"
