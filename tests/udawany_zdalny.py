"""Pomocnik testów instalacji przez SSH: zdalny komputer z udawanym uv, systemd i gitem głównego."""

import json
import shutil
import sys
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

from pulsator.system import WynikPolecenia
from pulsator.zbieracz import KLUCZ_OBIEGU
from tests.udawany_ssh import PoleceniaTylkoUdawanySsh, UdawanySsh

KATALOG_PROJEKTU = Path(__file__).resolve().parent.parent
SCIEZKI_PAKIETU = ("pyproject.toml", "README.md", "pulsator")
# Zdalny PATH ma tylko te narzędzia i udawane programy: prawdziwy uv ani systemctl nie padnie.
NARZEDZIA = ("sh", "uname", "mkdir", "cat", "wc", "rm", "id", "env", "cp")

UDAWANY_UV = """#!{python}
import json
import os
import shutil
import sys
import tarfile
from pathlib import Path

dom = Path(os.environ["HOME"])
with (dom / "uv-wywolania.jsonl").open("a", encoding="utf-8") as plik:
    plik.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:4] != ["tool", "install", "--force"] or len(sys.argv) != 5:
    sys.stderr.write("udawany uv: nieznane polecenie\\n")
    sys.exit(2)
cel = dom / ".local" / "share" / "uv" / "tools" / "pulsator"
shutil.rmtree(cel, ignore_errors=True)
cel.mkdir(parents=True)
with tarfile.open(sys.argv[4]) as tar:
    tar.extractall(cel, filter="data")
(zrodla,) = list(cel.iterdir())
katalog_bin = dom / ".local" / "bin"
katalog_bin.mkdir(parents=True, exist_ok=True)
skrypt = katalog_bin / "pulsator"
skrypt.write_text(
    "#!" + sys.executable + "\\nimport sys\\nsys.path.insert(0, " + repr(str(zrodla)) + ")\\n"
    "from pulsator.cli import main\\nsys.exit(main())\\n",
    encoding="utf-8",
)
skrypt.chmod(0o755)
"""

# Udawane systemctl, loginctl, launchctl i journalctl. Start usługi (restart albo bootstrap)
# zapisuje obieg zbieracza w bazie, chyba że w HOME leży plik `usluga-nie-wstaje`.
# Plik `usluga-wylaczona` udaje usługę, której nie ma, dopóki ktoś nie założy jej od nowa.
UDAWANY_SYSTEM = """#!{python}
import os
import platform
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

dom = Path(os.environ["HOME"])
nazwa = Path(sys.argv[0]).name
arg = sys.argv[1:]
zepsuta = (dom / "usluga-nie-wstaje").exists()
wylaczona = dom / "usluga-wylaczona"
zaladowana = dom / "launchd-zaladowana"
if nazwa == "journalctl":
    plik = dom / "usluga-dziennik"
    sys.stdout.write(plik.read_text(encoding="utf-8") if plik.exists() else "")
    sys.exit(0)
if "is-active" in arg:
    stan = "inactive" if wylaczona.exists() else "activating" if zepsuta else "active"
    print(stan)
    sys.exit(0 if stan == "active" else 3)
if nazwa == "launchctl" and arg[:1] == ["print"] and arg[-1].count("/") == 2:
    if wylaczona.exists() or not zaladowana.exists():
        sys.exit(113)
    print("state = waiting" if zepsuta else "state = running")
    sys.exit(0)
with (dom / "system-wywolania.log").open("a", encoding="utf-8") as plik:
    plik.write(nazwa + " " + " ".join(arg) + "\\n")
if nazwa == "loginctl":
    print("yes")
if "bootout" in arg:
    zaladowana.unlink(missing_ok=True)
if "restart" in arg or "bootstrap" in arg:
    wylaczona.unlink(missing_ok=True)
    zaladowana.touch()
if ("restart" in arg or "bootstrap" in arg) and not zepsuta:
    c = sqlite3.connect(Path(os.environ["XDG_DATA_HOME"]) / "pulsator" / "pulsator.sqlite")
    c.execute("INSERT OR REPLACE INTO maszyna VALUES (?, ?)", (platform.node(), platform.system()))
    c.execute(
        "REPLACE INTO ustawienia VALUES (?, ?)", ({klucz_obiegu!r}, datetime.now(UTC).isoformat())
    )
    c.commit()
    c.close()
"""

UDAWANY_CURL = """#!/bin/sh
echo "$*" >> "$HOME/curl-wywolania.log"
echo 'mkdir -p "$HOME/.local/bin" && cp "{uv}" "$HOME/.local/bin/uv"'
"""


def _program(plik: Path, tresc: str) -> None:
    plik.write_text(tresc, encoding="utf-8")
    plik.chmod(0o755)


@dataclass
class ZdalnyKomputer:
    """Katalogi udawanego zdalnego komputera i dzienniki tego, co na nim uruchomiono."""

    home: Path
    dane: Path
    katalog_bin: Path

    def _linie(self, nazwa: str) -> list[str]:
        plik = self.home / nazwa
        return plik.read_text(encoding="utf-8").splitlines() if plik.exists() else []

    def uv(self) -> list[list[str]]:
        return [json.loads(w) for w in self._linie("uv-wywolania.jsonl")]

    def system(self) -> list[str]:
        return self._linie("system-wywolania.log")

    def curl(self) -> list[str]:
        return self._linie("curl-wywolania.log")

    def wylacz_usluge(self) -> None:
        """Usługi Pulsatora tam nie ma (jak po nieudanym bootstrapie), aż ktoś ją założy."""
        (self.home / "usluga-wylaczona").touch()

    def usluga_wylaczona(self) -> bool:
        return (self.home / "usluga-wylaczona").exists()


def przygotuj_zdalny(
    ssh: UdawanySsh, adres: str, *, z_uv: bool = True, z_curl: bool = True
) -> ZdalnyKomputer:
    """Rejestruje host z czystym HOME i PATH z samych udawanych programów."""
    home, dane = ssh.dodaj_host(adres)
    katalog_bin = home.parent / "bin"
    zapas = home.parent / "zapas"
    for katalog in (katalog_bin, zapas):
        katalog.mkdir()
    for narzedzie in NARZEDZIA:
        prawdziwe = shutil.which(narzedzie)
        assert prawdziwe, f"brak narzędzia {narzedzie} na komputerze testów"
        (katalog_bin / narzedzie).symlink_to(prawdziwe)
    _program(zapas / "uv", UDAWANY_UV.format(python=sys.executable))
    if z_uv:
        shutil.copy(zapas / "uv", katalog_bin / "uv")
    if z_curl:
        _program(katalog_bin / "curl", UDAWANY_CURL.format(uv=zapas / "uv"))
    for nazwa in ("systemctl", "loginctl", "launchctl", "journalctl"):
        _program(
            katalog_bin / nazwa,
            UDAWANY_SYSTEM.format(python=sys.executable, klucz_obiegu=KLUCZ_OBIEGU),
        )
    ssh.zmien_konfig("path", str(katalog_bin), adres)
    ssh.zmien_konfig("zbieracz", False, adres)  # obieg zapisuje tu dopiero start usługi
    return ZdalnyKomputer(home, dane, katalog_bin)


def _bez_smieci(wpis: tarfile.TarInfo) -> tarfile.TarInfo | None:
    return None if "__pycache__" in wpis.name or wpis.name.endswith("wydanie.json") else wpis


@dataclass
class PoleceniaGlownego:
    """Polecenia komputera głównego: ssh idzie do udawanego ssh, a git jest udawany.

    `git archive` pakuje kod z katalogu projektu, więc zdalny komputer dostaje prawdziwy pakiet.
    """

    ssh: PoleceniaTylkoUdawanySsh
    git: list[list[str]] = field(default_factory=list)

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        if polecenie[0] != "git":
            return self.ssh.uruchom(polecenie, kodowanie, limit_s, wejscie)
        self.git.append(list(polecenie))
        if "archive" not in polecenie:
            return WynikPolecenia(127, "", "nieznane polecenie gita")
        przedrostek = next(a for a in polecenie if a.startswith("--prefix=")).split("=", 1)[1]
        with tarfile.open(polecenie[polecenie.index("-o") + 1], "w") as tar:
            for nazwa in SCIEZKI_PAKIETU:
                tar.add(KATALOG_PROJEKTU / nazwa, arcname=przedrostek + nazwa, filter=_bez_smieci)
        return WynikPolecenia(0, "", "")
