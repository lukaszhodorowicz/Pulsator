"""Testy współpracy `utworz_automat_ze_skilla` z harmonogramami cron, launchd i Windows."""

import plistlib
from pathlib import Path
from typing import Any

import pytest

from pulsator.baza import Baza
from pulsator.harmonogram import HarmonogramCron, HarmonogramLaunchd, HarmonogramWindows
from pulsator.nowy_automat import utworz_automat_ze_skilla
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ

PORY_NOWEGO_AUTOMATU: list[tuple[dict[str, Any], str, tuple[str, Any], list[str]]] = [
    (
        {"tryb": "dzien", "godzina": "07:30"},
        "30 7 * * *",
        ("StartCalendarInterval", {"Hour": 7, "Minute": 30}),
        ["/sc", "DAILY", "/st", "07:30"],
    ),
    (
        {"tryb": "co", "co": 15, "jednostka": "min"},
        "*/15 * * * *",
        ("StartInterval", 900),
        ["/sc", "MINUTE", "/mo", "15"],
    ),
    (
        {"tryb": "co", "co": 3, "jednostka": "godz"},
        "0 */3 * * *",
        ("StartInterval", 10800),
        ["/sc", "HOURLY", "/mo", "3"],
    ),
    (
        {"tryb": "dni", "dni": ["pn", "sr", "pt"], "godzina": "08:15"},
        "15 8 * * 1,3,5",
        (
            "StartCalendarInterval",
            [
                {"Weekday": 1, "Hour": 8, "Minute": 15},
                {"Weekday": 3, "Hour": 8, "Minute": 15},
                {"Weekday": 5, "Hour": 8, "Minute": 15},
            ],
        ),
        ["/sc", "WEEKLY", "/d", "MON,WED,FRI", "/st", "08:15"],
    ),
    (
        {"tryb": "dni", "dni": ["pn", "wt", "sr", "cz", "pt"], "godzina": "07:00"},
        "0 7 * * 1,2,3,4,5",
        (
            "StartCalendarInterval",
            [
                {"Weekday": 1, "Hour": 7, "Minute": 0},
                {"Weekday": 2, "Hour": 7, "Minute": 0},
                {"Weekday": 3, "Hour": 7, "Minute": 0},
                {"Weekday": 4, "Hour": 7, "Minute": 0},
                {"Weekday": 5, "Hour": 7, "Minute": 0},
            ],
        ),
        ["/sc", "WEEKLY", "/d", "MON,TUE,WED,THU,FRI", "/st", "07:00"],
    ),
]


class _UdawanySystemOK(UdawanePolecenia):
    """Zwraca kod 0 dla wszystkich wywołań (używane, gdy UUID w ID jest losowany)."""

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        super().uruchom(polecenie, kodowanie, limit_s, wejscie)
        return WynikPolecenia(0, "", "")


@pytest.mark.parametrize(("pora", "wzor_cron", "plist_pora", "win_arg"), PORY_NOWEGO_AUTOMATU)
def test_S26_S27_nowy_automat_ze_skilla_zapisuje_sie_we_wszystkich_harmonogramach(
    baza: Baza,
    tmp_path: Path,
    pora: dict[str, Any],
    wzor_cron: str,
    plist_pora: tuple[str, Any],
    win_arg: list[str],
) -> None:
    """S26, S27: realny automat z `utworz_automat_ze_skilla` (`pulsator:<hex>`) zapisuje się
    w cron, launchd i schtasks z pełnym ID w `pulsator uruchom` i bezpieczną nazwą wpisu."""
    ladunek = {"skill": "inbox", "co_ma_zrobic": "Sprawdź pocztę", "pora": pora, "grupa": "Poczta"}

    # 1. Cron
    sys_cron = _UdawanySystemOK()
    wynik_cron = utworz_automat_ze_skilla(
        baza,
        HarmonogramCron(sys_cron, StalyZegar(TERAZ), katalog_kopii=tmp_path / "kopie"),
        ladunek,
    )
    id_cron: str = wynik_cron["id"]
    slug_cron = id_cron.removeprefix("pulsator:")
    assert baza.automat(id_cron) is not None
    oczekiwany_cron = f"{wzor_cron} pulsator uruchom {id_cron} # pulsator:{slug_cron}\n"
    assert sys_cron.wejscia[-1] == oczekiwany_cron

    # 2. Launchd
    sys_mac = _UdawanySystemOK()
    katalog_plist = tmp_path / "launchd"
    wynik_mac = utworz_automat_ze_skilla(
        baza,
        HarmonogramLaunchd(katalog=katalog_plist, polecenia=sys_mac, uid=501, system="Darwin"),
        ladunek,
    )
    id_mac: str = wynik_mac["id"]
    slug_mac = id_mac.removeprefix("pulsator:")
    assert baza.automat(id_mac) is not None
    plist = katalog_plist / f"pl.pulsator.{slug_mac}.plist"
    assert plist.is_file()
    dane = plistlib.loads(plist.read_bytes())
    assert dane["Label"] == f"pl.pulsator.{slug_mac}"
    assert dane["ProgramArguments"] == ["pulsator", "uruchom", id_mac]
    assert dane[plist_pora[0]] == plist_pora[1]
    assert sys_mac.wywolania == [["launchctl", "bootstrap", "gui/501", str(plist)]]

    # 3. Windows
    sys_win = _UdawanySystemOK()
    wynik_win = utworz_automat_ze_skilla(
        baza, HarmonogramWindows(polecenia=sys_win, system="Windows"), ladunek
    )
    id_win: str = wynik_win["id"]
    slug_win = id_win.removeprefix("pulsator:")
    assert baza.automat(id_win) is not None
    assert sys_win.wywolania == [
        [
            "schtasks",
            "/create",
            "/f",
            "/tn",
            f"\\Pulsator\\{slug_win}",
            "/tr",
            f"pulsator uruchom {id_win}",
            *win_arg,
        ]
    ]
