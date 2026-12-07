"""Testy usuwania automatu launchd, Harmonogramu Windows i Pulsatora: kopia przed zmianą, 403."""

import plistlib
from pathlib import Path

import pytest

from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.model import Automat, Zrodlo
from pulsator.sterowanie import BladSterowania, SterownikPulsatora
from pulsator.sterowanie.launchd import SterownikLaunchd
from pulsator.sterowanie.windows import SterownikWindows
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ
from tests.test_usun_cron_systemd import SzpiegPolecen

OK = WynikPolecenia(0, "", "")


def _automat(id_: str, zrodlo: Zrodlo) -> Automat:
    return Automat(id=id_, maszyna="m", zrodlo=zrodlo, nazwa=id_, polecenie="p", wstrzymany=True)


def test_S31_launchd_usun_kopia_przed_bootout_i_przeniesienie_plist(tmp_path: Path) -> None:
    """Launchd: kopia plist przed bootout, usunięcie tylko tego plistu."""
    katalog = tmp_path / "LaunchAgents"
    kopie = tmp_path / "kopie-launchd"
    katalog.mkdir()
    plik = katalog / "kopia-nocna.plist"
    inny = katalog / "inny.plist"
    tresc = plistlib.dumps({"Label": "pl.kopia", "ProgramArguments": ["/bin/true"]})
    plik.write_bytes(tresc)
    inny.write_bytes(plistlib.dumps({"Label": "pl.inny", "ProgramArguments": ["/bin/echo"]}))

    kopia_przed_bootout: list[bool] = []

    def sprawdz_przed(polecenie: list[str]) -> None:
        if polecenie[:2] == ["launchctl", "bootout"]:
            zapisane = list(kopie.glob("*.plist"))
            kopia_przed_bootout.append(bool(zapisane) and zapisane[0].read_bytes() == tresc)

    system = SzpiegPolecen(
        {("launchctl", "bootout", "gui/501/pl.kopia"): WynikPolecenia(3, "", "No such process")},
        przed=sprawdz_przed,
    )
    sterownik = SterownikLaunchd(
        system, katalog=katalog, uid=501, zegar=StalyZegar(TERAZ), katalog_kopii=kopie
    )
    sterownik.usun(_automat("launchd:pl.kopia", "launchd"))

    assert kopia_przed_bootout == [True]
    assert system.wywolania == [["launchctl", "bootout", "gui/501/pl.kopia"]]
    assert not plik.exists()
    assert inny.exists()
    assert [p.read_bytes() for p in kopie.glob("*.plist")] == [tresc]


def test_launchd_usun_dowiazanie_poza_katalog_daje_403(tmp_path: Path) -> None:
    katalog = tmp_path / "LaunchAgents"
    obcy = tmp_path / "obcy"
    kopie = tmp_path / "kopie-launchd"
    katalog.mkdir()
    obcy.mkdir()
    cel = obcy / "sys.plist"
    cel.write_bytes(plistlib.dumps({"Label": "pl.sys", "ProgramArguments": ["/bin/true"]}))
    (katalog / "sys.plist").symlink_to(cel)

    system = UdawanePolecenia()
    sterownik = SterownikLaunchd(
        system, katalog=katalog, uid=501, zegar=StalyZegar(TERAZ), katalog_kopii=kopie
    )
    with pytest.raises(BladSterowania) as blad:
        sterownik.usun(_automat("launchd:pl.sys", "launchd"))
    assert blad.value.kod_http == 403
    assert system.wywolania == []
    assert cel.exists()


def test_S31_windows_usun_eksport_xml_przed_delete(tmp_path: Path) -> None:
    """Windows: eksport XML do katalogu kopii przed schtasks /delete."""
    kopie = tmp_path / "kopie-harmonogram"
    xml = '<?xml version="1.0"?><Task><Command>kopia.bat</Command></Task>'
    kopia_przed_delete: list[bool] = []

    def sprawdz_przed(polecenie: list[str]) -> None:
        if polecenie[:2] == ["schtasks", "/delete"]:
            pliki = list(kopie.glob("*.xml"))
            kopia_przed_delete.append(bool(pliki) and pliki[0].read_text(encoding="utf-8") == xml)

    system = SzpiegPolecen(
        {
            ("schtasks", "/query", "/tn", "\\Kopia nocna", "/xml"): WynikPolecenia(0, xml, ""),
            ("schtasks", "/delete", "/tn", "\\Kopia nocna", "/f"): OK,
        },
        przed=sprawdz_przed,
    )
    sterownik = SterownikWindows(system, zegar=StalyZegar(TERAZ), katalog_kopii=kopie)
    sterownik.usun(_automat("harmonogram:\\Kopia nocna", "harmonogram"))

    assert kopia_przed_delete == [True]
    assert system.wywolania == [
        ["schtasks", "/query", "/tn", "\\Kopia nocna", "/xml"],
        ["schtasks", "/delete", "/tn", "\\Kopia nocna", "/f"],
    ]


def test_windows_usun_blad_eksportu_nie_usuwa_zadania(tmp_path: Path) -> None:
    system = UdawanePolecenia(
        {("schtasks", "/query", "/tn", "\\X", "/xml"): WynikPolecenia(1, "", "Brak zadania")}
    )
    sterownik = SterownikWindows(system, zegar=StalyZegar(TERAZ), katalog_kopii=tmp_path)
    with pytest.raises(BladSterowania):
        sterownik.usun(_automat("harmonogram:\\X", "harmonogram"))
    assert system.wywolania == [["schtasks", "/query", "/tn", "\\X", "/xml"]]
    assert list(tmp_path.glob("*.xml")) == []


def test_windows_usun_zadanie_systemowe_daje_403(tmp_path: Path) -> None:
    system = UdawanePolecenia()
    sterownik = SterownikWindows(system, zegar=StalyZegar(TERAZ), katalog_kopii=tmp_path)
    with pytest.raises(BladSterowania) as blad:
        sterownik.usun(_automat("harmonogram:\\Microsoft\\Windows\\Update", "harmonogram"))
    assert blad.value.kod_http == 403
    assert system.wywolania == []


def test_S31_pulsator_usun_deleguje_do_harmonogramu() -> None:
    harmonogram = UdawanyHarmonogram()
    SterownikPulsatora(harmonogram).usun(_automat("pulsator:p1", "pulsator"))
    assert harmonogram.wywolania == [("usun", "pulsator:p1")]
