"""Testy instalacji na udawanym Macu i Windowsie: plist LaunchAgenta i zadanie schtasks (S34)."""

import plistlib
from pathlib import Path
from xml.etree import ElementTree

import pytest

from pulsator.baza import Baza
from pulsator.instalacja import BladInstalacji, odinstaluj, zainstaluj
from pulsator.instalacja.windows import tresc_zadania
from pulsator.system import UdawanePolecenia, WynikPolecenia
from tests.test_instalacja import OK, PANEL, _bez_pytania, _kontekst, _udawane, _z_haslem
from tests.udawany_launchd import UdawanyLaunchd

PLIST = "pl.pulsator.panel.plist"
MIT = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
USLUGA = "pl.pulsator.panel"
SCHTASKS_CREATE = ("schtasks", "/Create", "/TN", "Pulsator", "/XML")


def test_mac_launchagent_runatload_keepalive(tmp_path: Path, baza: Baza) -> None:
    """S34: LaunchAgent z RunAtLoad i KeepAlive uruchamia panel i trzyma go przy życiu."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    plik = tmp_path / "dom" / "Library" / "LaunchAgents" / PLIST
    polecenia = UdawanyLaunchd()
    assert zainstaluj(kontekst, polecenia, baza, _bez_pytania, polecenia.czekaj) == str(plik)
    dane = plistlib.loads(plik.read_bytes())
    assert dane["Label"] == "pl.pulsator.panel"
    assert dane["ProgramArguments"] == PANEL
    assert dane["RunAtLoad"] is True
    assert dane["KeepAlive"] is True
    assert dane["EnvironmentVariables"] == {"PATH": "/home/jan/.local/bin:/usr/bin"}
    assert dane["StandardErrorPath"] == str(tmp_path / "dane" / "panel.log")
    assert polecenia.wywolania == [
        ["launchctl", "print", "gui/501"],
        ["launchctl", "bootout", f"gui/501/{USLUGA}"],
        ["launchctl", "bootout", f"user/501/{USLUGA}"],
        ["launchctl", "print", f"gui/501/{USLUGA}"],
        ["launchctl", "print", f"user/501/{USLUGA}"],
        ["launchctl", "bootstrap", "gui/501", str(plik)],
        ["launchctl", "print", f"gui/501/{USLUGA}"],
    ]
    assert polecenia.przerwy == []


def test_mac_ponowna_instalacja_przeladowuje_dzialajacego_agenta(
    tmp_path: Path, baza: Baza
) -> None:
    """S34: ponowna instalacja na Macu wyładowuje starego agenta przed startem nowej wersji."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    plik = tmp_path / "dom" / "Library" / "LaunchAgents" / PLIST
    polecenia = UdawanyLaunchd()
    zainstaluj(kontekst, polecenia, baza, _bez_pytania, polecenia.czekaj)
    nowy_program = ["/Users/jan/.local/share/uv/tools/pulsator-2/bin/python", "-m", "pulsator"]
    nowy = _kontekst(tmp_path, "Darwin", program=nowy_program)
    polecenia.wywolania.clear()
    zainstaluj(nowy, polecenia, baza, _bez_pytania, polecenia.czekaj)
    assert polecenia.wywolania == [
        ["launchctl", "print", "gui/501"],
        ["launchctl", "bootout", f"gui/501/{USLUGA}"],
        ["launchctl", "bootout", f"user/501/{USLUGA}"],
        ["launchctl", "print", f"gui/501/{USLUGA}"],
        ["launchctl", "print", f"user/501/{USLUGA}"],
        ["launchctl", "bootstrap", "gui/501", str(plik)],
        ["launchctl", "print", f"gui/501/{USLUGA}"],
    ]
    assert polecenia.przerwy == []
    dane = plistlib.loads(plik.read_bytes())
    assert dane["ProgramArguments"][:3] == nowy_program
    assert baza.sciezka.exists()


def test_mac_blad_bootstrap(tmp_path: Path, baza: Baza) -> None:
    with pytest.raises(BladInstalacji, match="launchctl bootstrap"):
        zainstaluj(_z_haslem(_kontekst(tmp_path, "Darwin")), _udawane(), baza, _bez_pytania)


def test_mac_odinstaluj(tmp_path: Path, baza: Baza) -> None:
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    plik = tmp_path / "dom" / "Library" / "LaunchAgents" / PLIST
    launchd = UdawanyLaunchd()
    zainstaluj(kontekst, launchd, baza, _bez_pytania, launchd.czekaj)
    polecenia = _udawane()
    odinstaluj(kontekst, polecenia, baza)
    assert polecenia.wywolania == [
        ["launchctl", "bootout", "gui/501/pl.pulsator.panel"],
        ["launchctl", "bootout", "user/501/pl.pulsator.panel"],
    ]
    assert not plik.exists()
    assert baza.sciezka.exists()


class ZapisXml(UdawanePolecenia):
    """Przy schtasks /Create czyta plik XML, zanim instalacja go skasuje."""

    xml: str = ""

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        wynik = super().uruchom(polecenie, kodowanie, limit_s, wejscie)
        if tuple(polecenie[:5]) != SCHTASKS_CREATE:
            return wynik
        self.xml = Path(polecenie[5]).read_text(encoding="utf-16")
        return OK


def test_windows_zadanie_przy_starcie_systemu(tmp_path: Path, baza: Baza) -> None:
    """S34, S35: zadanie Harmonogramu z wyzwalaczem startu systemu, bez logowania (S4U)."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Windows", uzytkownik="DOM\\jan", uid=None))
    polecenia = ZapisXml({("schtasks", "/Run", "/TN", "Pulsator"): OK})
    zainstaluj(kontekst, polecenia, baza, _bez_pytania)
    xml_plik = str(tmp_path / "dane" / "zadanie-pulsator.xml")
    assert polecenia.wywolania == [
        [*SCHTASKS_CREATE, xml_plik, "/F"],
        ["schtasks", "/End", "/TN", "Pulsator"],
        ["schtasks", "/Run", "/TN", "Pulsator"],
    ]
    assert not Path(xml_plik).exists(), "plik XML sprzątnięty po założeniu zadania"
    zadanie = ElementTree.fromstring(polecenia.xml.split("?>", 1)[1])
    assert zadanie.find(f"{MIT}Triggers/{MIT}BootTrigger") is not None
    assert zadanie.findtext(f"{MIT}Principals/{MIT}Principal/{MIT}UserId") == "DOM\\jan"
    assert zadanie.findtext(f"{MIT}Principals/{MIT}Principal/{MIT}LogonType") == "S4U"
    assert zadanie.findtext(f"{MIT}Settings/{MIT}ExecutionTimeLimit") == "PT0S"
    assert zadanie.findtext(f"{MIT}Settings/{MIT}DisallowStartIfOnBatteries") == "false"
    assert zadanie.findtext(f"{MIT}Actions/{MIT}Exec/{MIT}Command") == PANEL[0]
    argumenty = zadanie.findtext(f"{MIT}Actions/{MIT}Exec/{MIT}Arguments")
    assert argumenty == "-m pulsator --jezyk-z-danych panel --host 0.0.0.0 --port 8790"


def test_windows_cudzyslowy_w_xml(tmp_path: Path) -> None:
    kontekst = _kontekst(tmp_path, "Windows", program=["C:\\P y\\python.exe", "-m", "a b&c"])
    xml = tresc_zadania(kontekst)
    assert "<Command>C:\\P y\\python.exe</Command>" in xml
    assert '<Arguments>-m "a b&amp;c" --jezyk-z-danych panel' in xml


def test_windows_bez_uprawnien_radzi_administratora(tmp_path: Path, baza: Baza) -> None:
    kontekst = _z_haslem(_kontekst(tmp_path, "Windows"))
    with pytest.raises(BladInstalacji, match="administrator"):
        zainstaluj(kontekst, _udawane(), baza, _bez_pytania)
    assert not (tmp_path / "dane" / "zadanie-pulsator.xml").exists()


def test_windows_ponowna_instalacja_zatrzymuje_zadanie_przed_uruchomieniem(
    tmp_path: Path, baza: Baza
) -> None:
    """S34: ponowna instalacja na Windowsie zatrzymuje działające zadanie przed /Run."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Windows", uzytkownik="DOM\\jan", uid=None))
    pierwsze = ZapisXml({("schtasks", "/Run", "/TN", "Pulsator"): OK})
    zainstaluj(kontekst, pierwsze, baza, _bez_pytania)

    nowy_program = ["C:\\Users\\jan\\pulsator-2\\python.exe", "-m", "pulsator"]
    nowy = _kontekst(tmp_path, "Windows", uzytkownik="DOM\\jan", uid=None, program=nowy_program)
    drugie = ZapisXml(
        {
            ("schtasks", "/End", "/TN", "Pulsator"): OK,
            ("schtasks", "/Run", "/TN", "Pulsator"): OK,
        }
    )
    zainstaluj(nowy, drugie, baza, _bez_pytania)
    xml_plik = str(tmp_path / "dane" / "zadanie-pulsator.xml")
    assert drugie.wywolania == [
        [*SCHTASKS_CREATE, xml_plik, "/F"],
        ["schtasks", "/End", "/TN", "Pulsator"],
        ["schtasks", "/Run", "/TN", "Pulsator"],
    ]
    zadanie = ElementTree.fromstring(drugie.xml.split("?>", 1)[1])
    assert zadanie.findtext(f"{MIT}Actions/{MIT}Exec/{MIT}Command") == nowy_program[0]
    assert baza.sciezka.exists()


def test_windows_odinstaluj(tmp_path: Path, baza: Baza) -> None:
    polecenia = _udawane((("schtasks", "/Delete", "/TN", "Pulsator", "/F"), OK))
    odinstaluj(_kontekst(tmp_path, "Windows"), polecenia, baza)
    assert polecenia.wywolania == [
        ["schtasks", "/End", "/TN", "Pulsator"],
        ["schtasks", "/Delete", "/TN", "Pulsator", "/F"],
    ]
    assert baza.sciezka.exists()
