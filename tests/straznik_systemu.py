"""Strażnik maszyny w testach: tymczasowy HOME i atrapy poleceń systemu, które odmawiają."""

import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

# Polecenia, którymi test mógłby ruszyć usługi, automaty albo konfigurację prawdziwej maszyny.
STRZEZONE = (
    "systemctl",
    "loginctl",
    "journalctl",
    "launchctl",
    "crontab",
    "schtasks",
    "ssh",
    "scp",
    "sudo",
    "service",
    "uv",
    "claude",
)
ZMIENNA_DZIENNIKA = "PULSATOR_TEST_STRAZNIK"

ATRAPA = """#!/bin/sh
# Atrapa strażnika testów Pulsatora: prawdziwe polecenie systemu jest w testach zabronione.
dziennik="${{{zmienna}:-{dziennik}}}"
printf '%s %s\\t%s\\n' "$(basename "$0")" "$*" "${{PYTEST_CURRENT_TEST:-}}" >> "$dziennik"
echo "strażnik testów: zabronione prawdziwe polecenie $(basename "$0") $*" >&2
exit 97
"""


@dataclass(frozen=True)
class Straznik:
    """Katalogi strażnika: atrapy w PATH, tymczasowy HOME i dziennik zabronionych wywołań."""

    katalog: Path
    katalog_bin: Path
    home: Path
    dziennik: Path

    def wywolania(self) -> list[str]:
        """Zabronione wywołania zapisane przez atrapy (polecenie i test, który je wywołał)."""
        if not self.dziennik.exists():
            return []
        return [w for w in self.dziennik.read_text(encoding="utf-8").splitlines() if w.strip()]


def zaloz_straznika() -> Straznik:
    """Zakłada atrapy i podmienia środowisko procesu testów (dziedziczą je też podprocesy)."""
    katalog = Path(tempfile.mkdtemp(prefix="pulsator-straznik-"))
    katalog_bin = katalog / "bin"
    home = katalog / "home"
    dziennik = katalog / "zabronione.log"
    for k in (katalog_bin, home):
        k.mkdir()
    for nazwa in STRZEZONE:
        atrapa = katalog_bin / nazwa
        atrapa.write_text(
            ATRAPA.format(zmienna=ZMIENNA_DZIENNIKA, dziennik=dziennik), encoding="utf-8"
        )
        atrapa.chmod(0o755)

    prawdziwy_home = Path.home()
    if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ:
        # Przeglądarki Playwrighta zostają tam, gdzie są; inny HOME nie każe ich instalować.
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(prawdziwy_home / ".cache" / "ms-playwright")
    os.environ["HOME"] = str(home)
    for zmienna, podkatalog in (
        ("XDG_CONFIG_HOME", ".config"),
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_STATE_HOME", ".local/state"),
        ("XDG_CACHE_HOME", ".cache"),
    ):
        os.environ[zmienna] = str(home / podkatalog)
    # Bez szyny menedżera użytkownika `systemctl --user` nie dosięgnie prawdziwych usług.
    os.environ.pop("XDG_RUNTIME_DIR", None)
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    # `pulsator` w PATH to program z testowanego kodu, nie wersja zainstalowana na maszynie.
    katalog_pythona = str(Path(sys.executable).parent)
    stary = [c for c in os.environ.get("PATH", "").split(os.pathsep) if c]
    os.environ["PATH"] = os.pathsep.join([str(katalog_bin), katalog_pythona, *stary])
    return Straznik(katalog=katalog, katalog_bin=katalog_bin, home=home, dziennik=dziennik)


def usun_straznika(straznik: Straznik) -> None:
    shutil.rmtree(straznik.katalog, ignore_errors=True)
