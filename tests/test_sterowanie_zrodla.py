"""Testy sterowania automatami systemd, launchd, Harmonogramu Windows i Pulsatora (S30, S31)."""

import json
import plistlib
from pathlib import Path

import pytest

from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.model import Automat, Rodzaj, Zrodlo
from pulsator.sterowanie import BladSterowania, SterownikPulsatora
from pulsator.sterowanie.launchd import SterownikLaunchd
from pulsator.sterowanie.systemd import SterownikSystemd
from pulsator.sterowanie.windows import SterownikWindows
from pulsator.system import UdawanePolecenia, WynikPolecenia

OK = WynikPolecenia(0, "", "")
SC = ["systemctl", "--user"]
TIMERY = [*SC, "list-timers", "--all", "-o", "json"]


def _automat(id_: str, zrodlo: Zrodlo, rodzaj: Rodzaj = "porowy") -> Automat:
    return Automat(id=id_, maszyna="m", zrodlo=zrodlo, nazwa=id_, polecenie="p", rodzaj=rodzaj)


def _system(*polecenia: list[str]) -> UdawanePolecenia:
    return UdawanePolecenia({tuple(p): OK for p in polecenia})


# systemd


def test_S30_systemd_uruchom_startuje_usluge_bez_czekania() -> None:
    system = _system([*SC, "start", "--no-block", "kopia.service"])
    SterownikSystemd(system).uruchom(_automat("systemd:kopia.service", "systemd"))
    assert system.wywolania == [[*SC, "start", "--no-block", "kopia.service"]]


def test_S31_systemd_wstrzymaj_zatrzymuje_i_wylacza_timer_uslugi() -> None:
    """S31: timer znaleziony po polu activates; najpierw stop, potem disable."""
    timery = json.dumps([{"unit": "noc.timer", "activates": "kopia.service"}])
    system = _system([*SC, "stop", "noc.timer"], [*SC, "disable", "noc.timer"])
    system.wyniki[tuple(TIMERY)] = WynikPolecenia(0, timery, "")
    SterownikSystemd(system).wstrzymaj(_automat("systemd:kopia.service", "systemd"))
    assert system.wywolania[1:] == [[*SC, "stop", "noc.timer"], [*SC, "disable", "noc.timer"]]


def test_S31_systemd_wznow_wlacza_i_startuje_timer_o_nazwie_uslugi() -> None:
    """Wyłączony timer znika z list-timers, więc nazwa idzie od usługi."""
    system = _system([*SC, "enable", "kopia.timer"], [*SC, "start", "kopia.timer"])
    system.wyniki[tuple(TIMERY)] = WynikPolecenia(0, "[]", "")
    SterownikSystemd(system).wznow(_automat("systemd:kopia.service", "systemd"))
    assert system.wywolania[1:] == [[*SC, "enable", "kopia.timer"], [*SC, "start", "kopia.timer"]]


def test_systemd_usluga_ciagla_wstrzymana_sama() -> None:
    system = _system([*SC, "stop", "bot.service"], [*SC, "disable", "bot.service"])
    SterownikSystemd(system).wstrzymaj(_automat("systemd:bot.service", "systemd", "ciagly"))
    assert system.wywolania == [[*SC, "stop", "bot.service"], [*SC, "disable", "bot.service"]]


def test_systemd_blad_polecenia_przerywa() -> None:
    system = _system()
    system.wyniki[tuple(TIMERY)] = WynikPolecenia(0, "[]", "")
    system.wyniki[(*SC, "stop", "kopia.timer")] = WynikPolecenia(5, "", "Unit not loaded")
    with pytest.raises(BladSterowania, match="Unit not loaded"):
        SterownikSystemd(system).wstrzymaj(_automat("systemd:kopia.service", "systemd"))
    assert [*SC, "disable", "kopia.timer"] not in system.wywolania


# launchd


def test_S30_launchd_uruchom_kickstart() -> None:
    system = _system(["launchctl", "kickstart", "gui/501/pl.kopia"])
    SterownikLaunchd(system, katalog=Path("/brak"), uid=501).uruchom(
        _automat("launchd:pl.kopia", "launchd")
    )
    assert system.wywolania == [["launchctl", "kickstart", "gui/501/pl.kopia"]]


def test_S31_launchd_wstrzymaj_disable_i_wyladowanie() -> None:
    """S31: disable blokuje załadowanie, bootout zdejmuje już załadowany automat z harmonogramu."""
    system = _system(["launchctl", "disable", "gui/501/pl.kopia"])
    SterownikLaunchd(system, katalog=Path("/brak"), uid=501).wstrzymaj(
        _automat("launchd:pl.kopia", "launchd")
    )
    assert system.wywolania == [
        ["launchctl", "disable", "gui/501/pl.kopia"],
        ["launchctl", "bootout", "gui/501/pl.kopia"],
    ]


def test_S31_launchd_wznow_enable_i_zaladowanie_pliku(tmp_path: Path) -> None:
    plik = tmp_path / "kopia-nocna.plist"
    plik.write_bytes(plistlib.dumps({"Label": "pl.kopia", "ProgramArguments": ["/bin/true"]}))
    system = _system(["launchctl", "enable", "gui/501/pl.kopia"])
    SterownikLaunchd(system, katalog=tmp_path, uid=501).wznow(
        _automat("launchd:pl.kopia", "launchd")
    )
    assert system.wywolania == [
        ["launchctl", "enable", "gui/501/pl.kopia"],
        ["launchctl", "bootstrap", "gui/501", str(plik)],
    ]


def test_launchd_nieudane_disable_daje_blad() -> None:
    system = _system()
    with pytest.raises(BladSterowania):
        SterownikLaunchd(system, katalog=Path("/brak"), uid=501).wstrzymaj(
            _automat("launchd:pl.kopia", "launchd")
        )
    assert ["launchctl", "bootout", "gui/501/pl.kopia"] not in system.wywolania


# Harmonogram Windows


@pytest.mark.parametrize(
    ("metoda", "koniec"),
    [
        ("uruchom", ["/run"]),
        ("wstrzymaj", ["/change", "/disable"]),
        ("wznow", ["/change", "/enable"]),
    ],
)
def test_S30_S31_windows_schtasks(metoda: str, koniec: list[str]) -> None:
    """S30, S31: /run, /change /disable i /change /enable dla zadania po pełnej nazwie."""
    oczekiwane = ["schtasks", koniec[0], "/tn", "\\Kopia nocna", *koniec[1:]]
    system = _system(oczekiwane)
    getattr(SterownikWindows(system), metoda)(_automat("harmonogram:\\Kopia nocna", "harmonogram"))
    assert system.wywolania == [oczekiwane]


def test_windows_blad_schtasks() -> None:
    with pytest.raises(BladSterowania):
        SterownikWindows(_system()).uruchom(_automat("harmonogram:\\X", "harmonogram"))


# Automaty Pulsatora


def test_S30_S31_automat_pulsatora_deleguje_do_harmonogramu() -> None:
    harmonogram = UdawanyHarmonogram()
    sterownik = SterownikPulsatora(harmonogram)
    a = _automat("p1", "pulsator")
    sterownik.uruchom(a)
    sterownik.wstrzymaj(a)
    sterownik.wznow(a)
    assert harmonogram.wywolania == [("uruchom_teraz", "p1"), ("wstrzymaj", "p1"), ("wznow", "p1")]
