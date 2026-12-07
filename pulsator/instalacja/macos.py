"""macOS: LaunchAgent z RunAtLoad i KeepAlive, który trzyma panel przy życiu."""

import os
import plistlib
from pathlib import Path

from pulsator.baza import Baza
from pulsator.instalacja import Kontekst, wymagaj
from pulsator.system import Polecenia

ETYKIETA = "pl.pulsator.panel"


def plik_agenta(kontekst: Kontekst) -> Path:
    return kontekst.dom / "Library" / "LaunchAgents" / f"{ETYKIETA}.plist"


def tresc_plist(kontekst: Kontekst) -> bytes:
    """Agent rusza przy starcie sesji launchd i wstaje, gdy panel padnie."""
    dane: dict[str, object] = {
        "Label": ETYKIETA,
        "ProgramArguments": kontekst.polecenie_panelu(),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ProcessType": "Background",
        "StandardOutPath": str(kontekst.dane / "panel.log"),
        "StandardErrorPath": str(kontekst.dane / "panel.log"),
    }
    if kontekst.srodowisko:
        dane["EnvironmentVariables"] = dict(kontekst.srodowisko)
    return plistlib.dumps(dane)


RADA_GUI = "Powtórz: pulsator zainstaluj"
RADA_USER = (
    "Nikt nie jest zalogowany przy ekranie tego Maca, a launchd odmówił także w domenie"
    " użytkownika. Zaloguj się przy ekranie i powtórz: pulsator zainstaluj"
)


def _domeny(kontekst: Kontekst) -> list[str]:
    return [f"gui/{kontekst.uid}", f"user/{kontekst.uid}"]


def _wyladuj(kontekst: Kontekst, polecenia: Polecenia) -> None:
    """Agent mógł trafić do każdej z domen (instalacja przy ekranie albo przez SSH)."""
    for domena in _domeny(kontekst):
        polecenia.uruchom(["launchctl", "bootout", f"{domena}/{ETYKIETA}"])


def zainstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> str:
    """Zapisuje plist i ładuje agenta od nowa (stara wersja najpierw wyładowana).

    Domena gui/<uid> istnieje tylko, gdy użytkownik jest zalogowany przy ekranie; bez niej
    (sesja SSH na Macu po restarcie) agent idzie do user/<uid>.
    """
    plik = plik_agenta(kontekst)
    plik.parent.mkdir(parents=True, exist_ok=True)
    kontekst.dane.mkdir(parents=True, exist_ok=True)
    plik.write_bytes(tresc_plist(kontekst))
    gui, user = _domeny(kontekst)
    przy_ekranie = polecenia.uruchom(["launchctl", "print", gui]).kod == 0
    _wyladuj(kontekst, polecenia)
    wymagaj(
        polecenia,
        ["launchctl", "bootstrap", gui if przy_ekranie else user, str(plik)],
        RADA_GUI if przy_ekranie else RADA_USER,
    )
    return str(plik)


def odinstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None:
    _wyladuj(kontekst, polecenia)
    plik = plik_agenta(kontekst)
    if plik.exists():
        os.remove(plik)
