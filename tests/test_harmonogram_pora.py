"""Testy trzech trybów pory automatu Pulsatora i ich przekładu na systemy harmonogramu."""

import pytest

from pulsator.harmonogram import BladHarmonogramu, BladPory, Pora
from pulsator.harmonogram.pora import klucz_wpisu_automatu, sprawdz_id_automatu


def test_pora_codziennie_na_wszystkie_systemy() -> None:
    """Tryb 1 (codziennie o HH:MM) przekłada się na cron, launchd i schtasks."""
    pora = Pora.codziennie(7, 30)
    assert pora.slowami() == "codziennie o 07:30"
    assert pora.na_cron() == "30 7 * * *"
    assert pora.na_launchd() == {"StartCalendarInterval": {"Hour": 7, "Minute": 30}}
    assert pora.na_schtasks() == ["/sc", "DAILY", "/st", "07:30"]


def test_pora_co_minuty_na_wszystkie_systemy() -> None:
    """Tryb 2 (co N minut) przekłada się na cron, launchd StartInterval i schtasks MINUTE."""
    co15 = Pora.co_czas(15, "min")
    assert co15.slowami() == "co 15 min"
    assert co15.na_cron() == "*/15 * * * *"
    assert co15.na_launchd() == {"StartInterval": 900}
    assert co15.na_schtasks() == ["/sc", "MINUTE", "/mo", "15"]

    co1 = Pora.co_czas(1, "min")
    assert co1.slowami() == "co minutę"
    assert co1.na_cron() == "* * * * *"
    assert co1.na_launchd() == {"StartInterval": 60}
    assert co1.na_schtasks() == ["/sc", "MINUTE", "/mo", "1"]


def test_pora_co_godziny_na_wszystkie_systemy() -> None:
    """Tryb 2 (co N godzin) przekłada się na cron, launchd StartInterval i schtasks HOURLY."""
    co1 = Pora.co_czas(1, "godz")
    assert co1.slowami() == "co godzinę"
    assert co1.na_cron() == "0 * * * *"
    assert co1.na_launchd() == {"StartInterval": 3600}
    assert co1.na_schtasks() == ["/sc", "HOURLY", "/mo", "1"]

    co4 = Pora.co_czas(4, "godz")
    assert co4.slowami() == "co 4 godz."
    assert co4.na_cron() == "0 */4 * * *"
    assert co4.na_launchd() == {"StartInterval": 14400}
    assert co4.na_schtasks() == ["/sc", "HOURLY", "/mo", "4"]


def test_pora_w_wybrane_dni_na_wszystkie_systemy() -> None:
    """Tryb 3 (w wybrane dni o HH:MM) przekłada się na cron, launchd i schtasks WEEKLY."""
    robocze = Pora.w_dni(["pt", "pn", "śr", "wt", "cz"], 8, 5)
    assert robocze.dni == ("pn", "wt", "sr", "cz", "pt")
    assert robocze.slowami() == "w dni: pn, wt, śr, cz, pt o 08:05"
    assert robocze.na_cron() == "5 8 * * 1,2,3,4,5"
    assert robocze.na_launchd() == {
        "StartCalendarInterval": [
            {"Weekday": 1, "Hour": 8, "Minute": 5},
            {"Weekday": 2, "Hour": 8, "Minute": 5},
            {"Weekday": 3, "Hour": 8, "Minute": 5},
            {"Weekday": 4, "Hour": 8, "Minute": 5},
            {"Weekday": 5, "Hour": 8, "Minute": 5},
        ]
    }
    assert robocze.na_schtasks() == [
        "/sc",
        "WEEKLY",
        "/d",
        "MON,TUE,WED,THU,FRI",
        "/st",
        "08:05",
    ]


def test_pora_jeden_dzien_w_launchd_to_pojedynczy_slownik() -> None:
    niedziela = Pora.w_dni(["nd"], 10, 0)
    assert niedziela.na_cron() == "0 10 * * 0"
    assert niedziela.na_launchd() == {
        "StartCalendarInterval": {"Weekday": 0, "Hour": 10, "Minute": 0}
    }
    assert niedziela.na_schtasks() == ["/sc", "WEEKLY", "/d", "SUN", "/st", "10:00"]


@pytest.mark.parametrize(
    ("tekst", "oczekiwana"),
    [
        ("codziennie o 07:00", Pora.codziennie(7, 0)),
        ("codziennie 19:45", Pora.codziennie(19, 45)),
        ("co minutę", Pora.co_czas(1, "min")),
        ("co 30 min", Pora.co_czas(30, "min")),
        ("co 15 minut", Pora.co_czas(15, "min")),
        ("co godzinę", Pora.co_czas(1, "godz")),
        ("co 2 godz.", Pora.co_czas(2, "godz")),
        ("co 3 godziny", Pora.co_czas(3, "godz")),
        ("co 6 godzin", Pora.co_czas(6, "godz")),
        ("w dni: pn, śr, pt o 08:15", Pora.w_dni(["pn", "sr", "pt"], 8, 15)),
        ("w dni robocze 07:00", Pora.w_dni(["pn", "wt", "sr", "cz", "pt"], 7, 0)),
        ("pn-pt 09:30", Pora.w_dni(["pn", "wt", "sr", "cz", "pt"], 9, 30)),
        ("w poniedziałki, w czwartki 06:00", Pora.w_dni(["pn", "cz"], 6, 0)),
        ("w niedziele 22:00", Pora.w_dni(["nd"], 22, 0)),
    ],
)
def test_odczyt_pory_z_opisu(tekst: str, oczekiwana: Pora) -> None:
    assert Pora.z_opisu(tekst) == oczekiwana
    assert Pora.z_opisu(oczekiwana.slowami()) == oczekiwana


def test_odczyt_pory_ze_slownika_okna_nowego_automatu() -> None:
    assert Pora.z_slownika({"tryb": "dzien", "godzina": "07:00"}) == Pora.codziennie(7, 0)
    assert Pora.z_slownika({"tryb": "co", "co": 20, "jednostka": "min"}) == Pora.co_czas(20, "min")
    assert Pora.z_slownika({"tryb": "dni", "dni": ["pn", "śr"], "godzina": "09:15"}) == Pora.w_dni(
        ["pn", "sr"], 9, 15
    )


@pytest.mark.parametrize(
    "zly_opis",
    ["", "bzdura", "codziennie o 25:00", "codziennie o 12:60", "co 0 min", "w dni: o 07:00"],
)
def test_bledny_opis_pory_rzuca_blad(zly_opis: str) -> None:
    with pytest.raises(BladPory):
        Pora.z_opisu(zly_opis)


def test_walidacja_zakresow_pory() -> None:
    with pytest.raises(BladPory):
        Pora.codziennie(24, 0)
    with pytest.raises(BladPory):
        Pora.co_czas(0, "min")
    with pytest.raises(BladPory):
        Pora.w_dni([], 7, 0)
    with pytest.raises(BladPory):
        Pora.w_dni(["nieznany"], 7, 0)
    with pytest.raises(BladPory):
        Pora.co_czas(90, "min").na_cron()
    with pytest.raises(BladPory):
        Pora.co_czas(25, "godz").na_cron()
    with pytest.raises(BladPory):
        Pora.co_czas(25, "godz").na_schtasks()


def test_walidacja_id_automatu_przyjmuje_pulsator_i_zwraca_bezpieczny_klucz() -> None:
    """Identyfikator `pulsator:<slug>` przechodzi walidację; klucz wpisu nie zawiera dwukropka."""
    assert sprawdz_id_automatu("pulsator:a1b2c3d4e5f6") == "pulsator:a1b2c3d4e5f6"
    assert klucz_wpisu_automatu("pulsator:a1b2c3d4e5f6") == "a1b2c3d4e5f6"
    assert sprawdz_id_automatu("raport-1_2.3") == "raport-1_2.3"
    assert klucz_wpisu_automatu("raport-1_2.3") == "raport-1_2.3"


@pytest.mark.parametrize(
    "zle_id",
    [
        "",
        "cron:stary",
        "systemd:backup.timer",
        "launchd:com.user.job",
        "harmonogram:\\Zadanie",
        "pulsator:",
        "pulsator:pulsator:abc",
        "pulsator:../zly",
        "pulsator:.ukryty",
        "pulsator:ze spacja",
    ],
)
def test_walidacja_id_automatu_odrzuca_cudze_prefiksy_i_niebezpieczne_znaki(zle_id: str) -> None:
    """S17: cudze prefiksy i niebezpieczne identyfikatory są odrzucane przez harmonogram."""
    with pytest.raises(BladHarmonogramu):
        sprawdz_id_automatu(zle_id)
    with pytest.raises(BladHarmonogramu):
        klucz_wpisu_automatu(zle_id)
