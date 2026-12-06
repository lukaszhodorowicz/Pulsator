"""Interfejs harmonogramu automatów zakładanych przez Pulsator oraz implementacje systemowe."""

import platform
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pulsator.harmonogram.cron import HarmonogramCron
from pulsator.harmonogram.launchd import HarmonogramLaunchd
from pulsator.harmonogram.pora import BladHarmonogramu, BladPory, Pora
from pulsator.harmonogram.windows import HarmonogramWindows
from pulsator.model import Automat
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.zegar import SystemowyZegar, Zegar

__all__ = [
    "BladHarmonogramu",
    "BladPory",
    "Harmonogram",
    "HarmonogramCron",
    "HarmonogramLaunchd",
    "HarmonogramWindows",
    "Pora",
    "UdawanyHarmonogram",
    "domyslny_harmonogram",
    "sciezka_pulsatora",
]


class Harmonogram(Protocol):
    def zapisz(self, automat: Automat) -> None: ...
    def usun(self, automat_id: str) -> None: ...
    def wstrzymaj(self, automat_id: str) -> None: ...
    def wznow(self, automat_id: str) -> None: ...
    def uruchom_teraz(self, automat_id: str) -> None: ...


@dataclass
class UdawanyHarmonogram:
    """Zapisuje wywołania zamiast zmieniać system."""

    wywolania: list[tuple[str, str]] = field(default_factory=list)

    def zapisz(self, automat: Automat) -> None:
        self.wywolania.append(("zapisz", automat.id))

    def usun(self, automat_id: str) -> None:
        self.wywolania.append(("usun", automat_id))

    def wstrzymaj(self, automat_id: str) -> None:
        self.wywolania.append(("wstrzymaj", automat_id))

    def wznow(self, automat_id: str) -> None:
        self.wywolania.append(("wznow", automat_id))

    def uruchom_teraz(self, automat_id: str) -> None:
        self.wywolania.append(("uruchom_teraz", automat_id))


def sciezka_pulsatora(python: str | None = None) -> str:
    """Ścieżka do `pulsator` w środowisku Pythona, inaczej z PATH, inaczej nazwa `pulsator`."""
    nazwa = "pulsator.exe" if sys.platform == "win32" else "pulsator"
    obok = Path(python or sys.executable).with_name(nazwa)
    if obok.is_file():
        return str(obok)
    return shutil.which("pulsator") or "pulsator"


def domyslny_harmonogram(
    *,
    polecenia: Polecenia | None = None,
    zegar: Zegar | None = None,
    system: str | None = None,
    katalog_launchd: Path | None = None,
    katalog_kopii: Path | None = None,
    uid: int | None = None,
    polecenie_pulsatora: str = "pulsator",
) -> Harmonogram:
    """Wybiera harmonogram właściwy dla systemu: Windows, launchd na Macu, inaczej cron."""
    sys_nazwa = system if system is not None else platform.system()
    system_polecen = polecenia or SystemowePolecenia()
    if sys_nazwa == "Windows":
        return HarmonogramWindows(
            polecenia=system_polecen,
            system=sys_nazwa,
            polecenie_pulsatora=polecenie_pulsatora,
        )
    if sys_nazwa == "Darwin":
        launchd = HarmonogramLaunchd(
            katalog=katalog_launchd,
            polecenia=system_polecen,
            uid=uid,
            system=sys_nazwa,
            polecenie_pulsatora=polecenie_pulsatora,
        )
        if launchd.dostepne():
            return launchd
    return HarmonogramCron(
        polecenia=system_polecen,
        zegar=zegar or SystemowyZegar(),
        katalog_kopii=katalog_kopii,
        polecenie_pulsatora=polecenie_pulsatora,
    )
