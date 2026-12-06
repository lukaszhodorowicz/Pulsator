"""Testy walidacji pory i zamiany na wzór crona oraz opis słowami."""

from typing import Any

import pytest

from pulsator.pora import BladPory, rozbierz_pore


@pytest.mark.parametrize(
    ("wejscie", "wzor", "slowami"),
    [
        ({"tryb": "dzien", "godzina": "07:00"}, "0 7 * * *", "codziennie 07:00"),
        ({"tryb": "codziennie", "godzina": "23:59"}, "59 23 * * *", "codziennie 23:59"),
        ({"tryb": "dzien", "godzina": "0:05"}, "5 0 * * *", "codziennie 00:05"),
        ({"tryb": "co", "co": 1, "jednostka": "min"}, "* * * * *", "co minutę"),
        ({"tryb": "co", "co": 15, "jednostka": "min"}, "*/15 * * * *", "co 15 min"),
        ({"tryb": "co", "co": 59, "jednostka": "min"}, "*/59 * * * *", "co 59 min"),
        ({"tryb": "co", "co": 1, "jednostka": "godz"}, "0 * * * *", "co godzinę"),
        ({"tryb": "co", "co": 2, "jednostka": "godz"}, "0 */2 * * *", "co 2 godziny"),
        ({"tryb": "co", "co": 6, "jednostka": "godz"}, "0 */6 * * *", "co 6 godzin"),
        ({"tryb": "co", "co": 23, "jednostka": "godz"}, "0 */23 * * *", "co 23 godziny"),
        (
            {"tryb": "dni", "dni": ["pn", "wt", "sr", "cz", "pt"], "godzina": "07:30"},
            "30 7 * * 1,2,3,4,5",
            "w dni robocze 07:30",
        ),
        (
            {"tryb": "dni", "dni": ["nd", "śr", "pn", "pn"], "godzina": "09:15"},
            "15 9 * * 1,3,0",
            "w poniedziałki, w środy, w niedziele 09:15",
        ),
    ],
)
def test_poprawna_pora(wejscie: dict[str, Any], wzor: str, slowami: str) -> None:
    pora = rozbierz_pore(wejscie)
    assert pora.wzor == wzor
    assert pora.slowami == slowami


@pytest.mark.parametrize(
    "wejscie",
    [
        None,
        "codziennie 07:00",
        {},
        {"tryb": "miesiac", "godzina": "07:00"},
        {"tryb": "dzien"},
        {"tryb": "dzien", "godzina": ""},
        {"tryb": "dzien", "godzina": "24:00"},
        {"tryb": "dzien", "godzina": "12:60"},
        {"tryb": "dzien", "godzina": "7:5"},
        {"tryb": "dzien", "godzina": "07"},
        {"tryb": "dzien", "godzina": 700},
        {"tryb": "co", "co": 0, "jednostka": "min"},
        {"tryb": "co", "co": -5, "jednostka": "min"},
        {"tryb": "co", "co": 60, "jednostka": "min"},
        {"tryb": "co", "co": 0, "jednostka": "godz"},
        {"tryb": "co", "co": 24, "jednostka": "godz"},
        {"tryb": "co", "co": True, "jednostka": "min"},
        {"tryb": "co", "co": "15", "jednostka": "min"},
        {"tryb": "co", "co": 1.5, "jednostka": "godz"},
        {"tryb": "co", "co": 10, "jednostka": "dni"},
        {"tryb": "co", "co": 10},
        {"tryb": "dni", "dni": [], "godzina": "07:00"},
        {"tryb": "dni", "dni": "pn", "godzina": "07:00"},
        {"tryb": "dni", "dni": ["pon"], "godzina": "07:00"},
        {"tryb": "dni", "dni": [1], "godzina": "07:00"},
        {"tryb": "dni", "dni": ["pn"], "godzina": "99:00"},
        {"tryb": "dni", "godzina": "07:00"},
    ],
)
def test_bledna_pora_rzuca_blad(wejscie: Any) -> None:
    with pytest.raises(BladPory) as info:
        rozbierz_pore(wejscie)
    assert info.value.klucz
