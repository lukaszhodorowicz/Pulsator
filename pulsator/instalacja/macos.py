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


def _domena(kontekst: Kontekst) -> str:
    return f"gui/{kontekst.uid}"


def zainstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> str:
    """Zapisuje plist i ładuje agenta od nowa (stara wersja najpierw wyładowana)."""
    plik = plik_agenta(kontekst)
    plik.parent.mkdir(parents=True, exist_ok=True)
    kontekst.dane.mkdir(parents=True, exist_ok=True)
    plik.write_bytes(tresc_plist(kontekst))
    polecenia.uruchom(["launchctl", "bootout", f"{_domena(kontekst)}/{ETYKIETA}"])
    wymagaj(polecenia, ["launchctl", "bootstrap", _domena(kontekst), str(plik)])
    return str(plik)


def odinstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None:
    polecenia.uruchom(["launchctl", "bootout", f"{_domena(kontekst)}/{ETYKIETA}"])
    plik = plik_agenta(kontekst)
    if plik.exists():
        os.remove(plik)
