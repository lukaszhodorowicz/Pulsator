"""Pomocnik testowy »udawany ssh«: skrypt ssh w PATH uruchamiający polecenia na osobnym HOME."""

import json
import os
import shutil
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from pulsator.system import SystemowePolecenia, WynikPolecenia
from pulsator.zbieracz import KLUCZ_OBIEGU

_PRAWDZIWE_URUCHOM = SystemowePolecenia.uruchom

SKRYPT_SSH = """#!{python}
import json
import os
import subprocess
import sys
from pathlib import Path

FLAGI_Z_WARTOSCIA = set("bcDEeFIiJLlmOopQRSWw")
konfig = json.loads(Path({konfig!r}).read_text(encoding="utf-8"))
argumenty = sys.argv[1:]
bez_wejscia = False
i = 0
while i < len(argumenty):
    a = argumenty[i]
    if a == "--":
        i += 1
        break
    if a.startswith("-") and len(a) >= 2:
        flaga = a[1]
        if flaga == "n":
            bez_wejscia = True
        if flaga in FLAGI_Z_WARTOSCIA and len(a) == 2:
            i += 2
        else:
            i += 1
        continue
    break

if i >= len(argumenty):
    sys.stderr.write("udawany ssh: brak adresu\\n")
    sys.exit(255)

adres = argumenty[i]
zdalne = " ".join(argumenty[i + 1 :])
hosty = konfig["hosty"]
cel = hosty.get(adres, konfig["domyslny"])

with Path(konfig["log"]).open("a", encoding="utf-8") as plik:
    plik.write(json.dumps({{"argv": argumenty, "adres": adres, "polecenie": zdalne}}) + "\\n")

if adres in konfig.get("niedostepne", []):
    sys.stderr.write("ssh: connect to host " + adres + " port 22: Connection refused\\n")
    sys.exit(255)

srodowisko = os.environ.copy()
srodowisko["HOME"] = cel["home"]
srodowisko["XDG_DATA_HOME"] = cel["xdg_data_home"]
katalog_pythona = str(Path(sys.executable).parent)
stary_path = srodowisko.get("PATH", "")
czesci_path = stary_path.split(os.pathsep) if stary_path else []
if cel.get("path"):
    srodowisko["PATH"] = cel["path"]
elif katalog_pythona not in czesci_path:
    srodowisko["PATH"] = katalog_pythona + (os.pathsep + stary_path if stary_path else "")

if not cel.get("path"):
    srodowisko["PATH"] = konfig["system"] + os.pathsep + srodowisko.get("PATH", "")

if cel.get("zbieracz", True):
    # Tamten komputer ma pracujący zbieracz: świeży obieg w jego bazie przed każdym poleceniem.
    import platform
    import sqlite3
    from datetime import UTC, datetime

    plik_bazy = Path(cel["xdg_data_home"]) / "pulsator" / "pulsator.sqlite"
    plik_bazy.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(plik_bazy, timeout=30)
    c.execute(
        "CREATE TABLE IF NOT EXISTS maszyna"
        " (nazwa TEXT PRIMARY KEY, system TEXT NOT NULL DEFAULT '')"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS ustawienia (klucz TEXT PRIMARY KEY, wartosc TEXT NOT NULL)"
    )
    c.execute("INSERT OR REPLACE INTO maszyna VALUES (?, ?)", (platform.node(), platform.system()))
    c.execute(
        "REPLACE INTO ustawienia VALUES (?, ?)", ({klucz_obiegu!r}, datetime.now(UTC).isoformat())
    )
    c.commit()
    c.close()

wynik = subprocess.run(
    ["/bin/sh", "-c", zdalne],
    env=srodowisko,
    stdin=subprocess.DEVNULL if bez_wejscia else None,
    check=False,
)
sys.exit(wynik.returncode)
"""

# Udawane systemctl, journalctl i launchctl zdalnego komputera: stan usługi z pliku w jego HOME.
UDAWANY_SYSTEM = """#!/bin/sh
stan=$(cat "$HOME/usluga-stan" 2>/dev/null || echo active)
case "$(basename "$0") $*" in
  systemctl*is-active*) echo "$stan"; [ "$stan" = active ] ;;
  journalctl*) cat "$HOME/usluga-dziennik" 2>/dev/null ;;
  launchctl*print*) [ "$stan" = active ] && echo "state = running" ;;
esac
"""


class PoleceniaTylkoUdawanySsh:
    """Polecenia przepuszczające wyłącznie skrypt ssh z katalogu testowego."""

    def __init__(self, katalog_bin: Path) -> None:
        self.katalog_bin = katalog_bin
        self._system = SystemowePolecenia()

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        if not polecenie or polecenie[0] != "ssh":
            raise AssertionError(
                f"test woła prawdziwe polecenie {polecenie}; dozwolony tylko udawany ssh"
            )
        sciezka = shutil.which("ssh")
        if sciezka is None or Path(sciezka).resolve().parent != self.katalog_bin.resolve():
            raise AssertionError(f"ssh w PATH ({sciezka}) nie wskazuje na {self.katalog_bin}")
        return _PRAWDZIWE_URUCHOM(self._system, polecenie, kodowanie, limit_s, wejscie)


@dataclass
class UdawanySsh:
    """Środowisko udawanego SSH z osobnym HOME, XDG_DATA_HOME i dziennikiem wywołań."""

    katalog_bin: Path
    home: Path
    xdg_data_home: Path
    plik_konfig: Path
    plik_logu: Path
    polecenia: PoleceniaTylkoUdawanySsh

    @property
    def sciezka_bazy(self) -> Path:
        return self.xdg_data_home / "pulsator" / "pulsator.sqlite"

    def dodaj_host(self, adres: str) -> tuple[Path, Path]:
        """Rejestruje osobny HOME i XDG_DATA_HOME dla kolejnego adresu SSH."""
        bezpieczna = "".join(c if c.isalnum() or c in "-_" else "_" for c in adres)
        baza_hosta = self.home.parent / f"host_{bezpieczna}"
        home = baza_hosta / "home"
        dane = baza_hosta / "dane"
        home.mkdir(parents=True, exist_ok=True)
        dane.mkdir(parents=True, exist_ok=True)
        konfig = json.loads(self.plik_konfig.read_text(encoding="utf-8"))
        konfig["hosty"][adres] = {"home": str(home), "xdg_data_home": str(dane)}
        self.plik_konfig.write_text(json.dumps(konfig), encoding="utf-8")
        return home, dane

    def zmien_konfig(self, klucz: str, wartosc: Any, adres: str | None = None) -> None:
        """Ustawia pole konfiguracji: hosta `adres` (np. path) albo ogólne (np. niedostepne)."""
        konfig = json.loads(self.plik_konfig.read_text(encoding="utf-8"))
        (konfig["hosty"][adres] if adres else konfig)[klucz] = wartosc
        self.plik_konfig.write_text(json.dumps(konfig), encoding="utf-8")

    def ustaw_usluge(self, home: Path, stan: str, dziennik: str = "") -> None:
        """Stan usługi (np. active, failed) i dziennik, które pokaże udawany systemd tego HOME."""
        (home / "usluga-stan").write_text(stan + "\n", encoding="utf-8")
        (home / "usluga-dziennik").write_text(dziennik, encoding="utf-8")

    def wywolania(self) -> list[dict[str, Any]]:
        if not self.plik_logu.exists():
            return []
        wiersze = self.plik_logu.read_text(encoding="utf-8").splitlines()
        return [json.loads(w) for w in wiersze if w.strip()]


@pytest.fixture
def udawany_ssh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> UdawanySsh:
    """Wstawia skrypt `ssh` do PATH testu; każde wywołanie działa lokalnie na osobnym HOME."""
    katalog_bin = tmp_path / "udawany_bin"
    home = tmp_path / "zdalny_home"
    xdg_data_home = tmp_path / "zdalny_dane"
    katalog_systemu = tmp_path / "udawany_system"
    for katalog in (katalog_bin, home, xdg_data_home, katalog_systemu):
        katalog.mkdir(parents=True, exist_ok=True)
    for nazwa in ("systemctl", "journalctl", "launchctl"):
        (katalog_systemu / nazwa).write_text(UDAWANY_SYSTEM, encoding="utf-8")
        (katalog_systemu / nazwa).chmod(0o755)

    plik_konfig = tmp_path / "udawany_ssh.json"
    plik_logu = tmp_path / "udawany_ssh_log.jsonl"
    plik_konfig.write_text(
        json.dumps(
            {
                "domyslny": {"home": str(home), "xdg_data_home": str(xdg_data_home)},
                "hosty": {},
                "log": str(plik_logu),
                "system": str(katalog_systemu),
            }
        ),
        encoding="utf-8",
    )

    skrypt = katalog_bin / "ssh"
    skrypt.write_text(
        SKRYPT_SSH.format(
            python=sys.executable, konfig=str(plik_konfig), klucz_obiegu=KLUCZ_OBIEGU
        ),
        encoding="utf-8",
    )
    skrypt.chmod(skrypt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    stary_path = os.environ.get("PATH", "")
    monkeypatch.setenv(
        "PATH", f"{katalog_bin}{os.pathsep}{stary_path}" if stary_path else str(katalog_bin)
    )

    polecenia = PoleceniaTylkoUdawanySsh(katalog_bin)
    monkeypatch.setattr(
        SystemowePolecenia,
        "uruchom",
        lambda _self, p, kodowanie=None, limit_s=None, wejscie=None: polecenia.uruchom(
            p, kodowanie, limit_s, wejscie
        ),
    )
    return UdawanySsh(
        katalog_bin=katalog_bin,
        home=home,
        xdg_data_home=xdg_data_home,
        plik_konfig=plik_konfig,
        plik_logu=plik_logu,
        polecenia=polecenia,
    )
