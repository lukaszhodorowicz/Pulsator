"""Testy wykrywania plików plist, parsowania launchctl print, dostępności i braku zapisu."""

import os
import plistlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from pulsator.model import Automat
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla import ZrodloAutomatow
from pulsator.zrodla.launchd import ZrodloLaunchd, parsuj_wydruk_launchctl
from tests.conftest import TERAZ


def zapisz_plist(
    katalog: Path,
    nazwa: str,
    dane: dict[str, Any],
    format_pliku: plistlib.PlistFormat = plistlib.FMT_XML,
) -> Path:
    sciezka = katalog / nazwa
    with sciezka.open("wb") as plik:
        plistlib.dump(dane, plik, fmt=format_pliku)
    return sciezka


def wydruk_launchctl(
    etykieta: str,
    *,
    stan: str = "waiting",
    pid: int | None = None,
    kod: int | str | None = 0,
    uruchomienia: int | None = None,
    sygnal: str | None = None,
) -> str:
    linie = [
        f"gui/501/{etykieta} = {{",
        "\tactive count = 0",
        f"\tpath = /Users/jan/Library/LaunchAgents/{etykieta}.plist",
        "\ttype = LaunchAgent",
        f"\tstate = {stan}",
        "\tproperties = {",
        "\t\tstate = ignored_nested",
        "\t}",
    ]
    if pid is not None:
        linie.append(f"\tpid = {pid}")
    if uruchomienia is not None:
        linie.append(f"\truns = {uruchomienia}")
    if kod is not None:
        linie.append(f"\tlast exit code = {kod}")
    if sygnal is not None:
        linie.append(f"\tlast terminating signal = {sygnal}")
    linie.append("}")
    return "\n".join(linie) + "\n"


def test_dostepne_tylko_na_macos() -> None:
    assert ZrodloLaunchd(system="Darwin").dostepne() is True
    assert ZrodloLaunchd(system="Linux").dostepne() is False
    assert ZrodloLaunchd(system="Windows").dostepne() is False
    assert ZrodloLaunchd().dostepne() is False


def test_brak_os_getuid_na_windowsie(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delattr(os, "getuid", raising=False)
    zrodlo_win = ZrodloLaunchd(system="Windows")
    assert zrodlo_win.dostepne() is False

    zapisz_plist(
        tmp_path,
        "com.jan.zadanie.plist",
        {"Label": "com.jan.zadanie", "Program": "/bin/true", "StartInterval": 300},
    )
    polecenia = UdawanePolecenia()
    zrodlo_bez_uid = ZrodloLaunchd(
        katalog=tmp_path, polecenia=polecenia, zegar=StalyZegar(TERAZ), system="Darwin"
    )
    [zadanie] = zrodlo_bez_uid.automaty()
    assert zrodlo_bez_uid.przebiegi(zadanie, TERAZ - timedelta(hours=1)) == []
    assert polecenia.wywolania == []

    polecenia_z_uid = UdawanePolecenia(
        {
            ("launchctl", "print", "gui/501/com.jan.zadanie"): WynikPolecenia(
                0, wydruk_launchctl("com.jan.zadanie", kod=0), ""
            )
        }
    )
    zrodlo_z_uid = ZrodloLaunchd(
        katalog=tmp_path,
        polecenia=polecenia_z_uid,
        zegar=StalyZegar(TERAZ),
        uid=501,
        system="Darwin",
    )
    assert len(zrodlo_z_uid.przebiegi(zadanie, TERAZ - timedelta(hours=1))) == 1


def test_parsuj_wydruk_launchctl_pelny_i_plaski() -> None:
    tekst = wydruk_launchctl(
        "com.jan.serwis", stan="running", pid=8421, kod="(never exited)", uruchomienia=3
    )
    odczyt = parsuj_wydruk_launchctl(tekst)
    assert odczyt.stan == "running"
    assert odczyt.pid == 8421
    assert odczyt.ostatni_kod is None
    assert odczyt.uruchomienia == 3

    blad = parsuj_wydruk_launchctl(
        wydruk_launchctl("com.jan.blad", stan="not running", kod=78, sygnal="Terminated: 15")
    )
    assert blad.stan == "not running"
    assert blad.pid is None
    assert blad.ostatni_kod == 78
    assert blad.sygnal == "Terminated: 15"

    plaski = parsuj_wydruk_launchctl("state = running\npid = 99\nlast exit code = 0\n")
    assert plaski.stan == "running"
    assert plaski.pid == 99
    assert plaski.ostatni_kod == 0


def test_wykrywanie_plist_xml_i_binarny_oraz_nowy_automat_S9(tmp_path: Path) -> None:
    """S9: nowy plik plist w ~/Library/LaunchAgents pojawia się automatycznie bez rejestrowania."""
    zapisz_plist(
        tmp_path,
        "com.jan.kopia.plist",
        {
            "Label": "com.jan.kopia",
            "ProgramArguments": ["/usr/bin/python3", "/Users/jan/kopia.py", "--szybko"],
            "StartCalendarInterval": {"Hour": 14, "Minute": 30},
        },
    )
    zapisz_plist(
        tmp_path,
        "com.jan.sync.plist",
        {
            "Label": "com.jan.sync",
            "Program": "/usr/local/bin/sync-tool",
            "ProgramArguments": ["sync-tool", "--all"],
            "StartInterval": 900,
            "RunAtLoad": True,
        },
        format_pliku=plistlib.FMT_BINARY,
    )
    (tmp_path / "uszkodzony.plist").write_text("to nie jest plist", encoding="utf-8")
    (tmp_path / "notatka.txt").write_text("ignorowane", encoding="utf-8")

    zrodlo: ZrodloAutomatow = ZrodloLaunchd(
        katalog=tmp_path,
        polecenia=UdawanePolecenia(),
        zegar=StalyZegar(TERAZ),
        uid=501,
        maszyna="mac-jana",
        system="Darwin",
    )
    lista = zrodlo.automaty()
    assert [a.id for a in lista] == ["launchd:com.jan.kopia", "launchd:com.jan.sync"]
    kopia, sync = lista
    assert kopia.zrodlo == "launchd"
    assert kopia.maszyna == "mac-jana"
    assert kopia.rodzaj == "porowy"
    assert kopia.polecenie == "/usr/bin/python3 /Users/jan/kopia.py --szybko"
    assert kopia.harmonogram_slowami == "codziennie 14:30"
    assert zrodlo.nastepny(kopia) == datetime(2026, 12, 6, 14, 30, tzinfo=UTC)

    assert sync.polecenie == "/usr/local/bin/sync-tool --all"
    assert sync.harmonogram_slowami == "co 15 min, przy logowaniu"
    assert zrodlo.nastepny(sync) == TERAZ + timedelta(minutes=15)

    # Dodanie nowego pliku plist w trakcie działania (S9)
    zapisz_plist(
        tmp_path,
        "com.jan.start.plist",
        {"Label": "com.jan.start", "Program": "/bin/echo", "RunAtLoad": True},
    )
    po_dodaniu = zrodlo.automaty()
    assert len(po_dodaniu) == 3
    start = [a for a in po_dodaniu if a.nazwa == "com.jan.start"][0]
    assert start.harmonogram_slowami == "przy logowaniu"
    assert zrodlo.nastepny(start) is None


def test_skladanie_program_i_argumentow_oraz_brak_katalogu(tmp_path: Path) -> None:
    nieistniejacy = tmp_path / "brak"
    assert ZrodloLaunchd(katalog=nieistniejacy, system="Darwin").automaty() == []

    zapisz_plist(
        tmp_path,
        "a.plist",
        {
            "Label": "com.jan.spacje",
            "Program": "/bin/sh",
            "ProgramArguments": ["-c", "echo a b"],
            "KeepAlive": False,
            "StartCalendarInterval": {"Minute": 30},
        },
    )
    zrodlo = ZrodloLaunchd(katalog=tmp_path, zegar=StalyZegar(TERAZ), system="Darwin")
    # nastepny() działa także przed wcześniejszym wywołaniem automaty()
    reczny = Automat(
        id="launchd:com.jan.spacje", maszyna="m", zrodlo="launchd", nazwa="x", polecenie=""
    )
    assert zrodlo.nastepny(reczny) == datetime(2026, 12, 6, 11, 30, tzinfo=UTC)

    [automat] = zrodlo.automaty()
    assert automat.rodzaj == "porowy"
    assert automat.polecenie == "/bin/sh -c 'echo a b'"


def test_tylko_katalog_uzytkownika_bez_automatow_systemu_S10(tmp_path: Path) -> None:
    """S10: czytany jest tylko katalog LaunchAgents użytkownika, nie systemowe katalogi."""
    uzytkownik = tmp_path / "Users" / "jan" / "Library" / "LaunchAgents"
    systemowy = tmp_path / "System" / "Library" / "LaunchAgents"
    uzytkownik.mkdir(parents=True)
    systemowy.mkdir(parents=True)

    zapisz_plist(
        uzytkownik,
        "com.jan.moje.plist",
        {"Label": "com.jan.moje", "Program": "/usr/local/bin/moje", "StartInterval": 300},
    )
    zapisz_plist(
        systemowy,
        "com.apple.aktualizacje.plist",
        {"Label": "com.apple.aktualizacje", "Program": "/usr/libexec/upd", "StartInterval": 60},
    )

    zrodlo = ZrodloLaunchd(katalog=uzytkownik, zegar=StalyZegar(TERAZ), system="Darwin")
    assert [a.nazwa for a in zrodlo.automaty()] == ["com.jan.moje"]


def test_bez_zapisu_do_systemu_ani_plikow_plist_S17(tmp_path: Path) -> None:
    """S17: samo czytanie źródła nie uruchamia poleceń zapisu ani nie zmienia plików plist."""
    plik = zapisz_plist(
        tmp_path,
        "com.jan.cudzy.plist",
        {
            "Label": "com.jan.cudzy",
            "Program": "/usr/local/bin/skrypt",
            "StartInterval": 600,
            "Disabled": True,
        },
    )
    przed = plik.read_bytes()
    polecenia = UdawanePolecenia(
        {
            ("launchctl", "print", "gui/501/com.jan.cudzy"): WynikPolecenia(
                113, "", "Could not find service"
            )
        }
    )
    zrodlo = ZrodloLaunchd(
        katalog=tmp_path, polecenia=polecenia, zegar=StalyZegar(TERAZ), uid=501, system="Darwin"
    )
    [cudzy] = zrodlo.automaty()
    assert cudzy.wstrzymany is True
    assert zrodlo.nastepny(cudzy) is None
    assert zrodlo.przebiegi(cudzy, TERAZ - timedelta(hours=1)) == []
    assert plik.read_bytes() == przed
    assert polecenia.wywolania == [["launchctl", "print", "gui/501/com.jan.cudzy"]]
