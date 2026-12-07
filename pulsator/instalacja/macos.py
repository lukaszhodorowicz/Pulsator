"""macOS: LaunchAgent z RunAtLoad i KeepAlive, który trzyma panel przy życiu."""

import os
import plistlib
from pathlib import Path

from pulsator.baza import Baza
from pulsator.instalacja import Kontekst, wymagaj
from pulsator.system import Polecenia

ETYKIETA = "pl.pulsator.panel"
ETYKIETA_ZBIERACZA = "pl.pulsator.zbieracz"
ETYKIETY = (ETYKIETA, ETYKIETA_ZBIERACZA)


def etykieta_uslugi(kontekst: Kontekst) -> str:
    return ETYKIETA_ZBIERACZA if kontekst.tylko_zbieracz else ETYKIETA


def plik_etykiety(kontekst: Kontekst, etykieta: str) -> Path:
    return kontekst.dom / "Library" / "LaunchAgents" / f"{etykieta}.plist"


def plik_agenta(kontekst: Kontekst) -> Path:
    return plik_etykiety(kontekst, etykieta_uslugi(kontekst))


def aktywna_etykieta(kontekst: Kontekst) -> str:
    """Etykieta usługi na tym Macu: z trybu kontekstu albo z pliku plist w LaunchAgents."""
    if kontekst.tylko_zbieracz:
        return ETYKIETA_ZBIERACZA
    if (
        plik_etykiety(kontekst, ETYKIETA_ZBIERACZA).exists()
        and not plik_etykiety(kontekst, ETYKIETA).exists()
    ):
        return ETYKIETA_ZBIERACZA
    return ETYKIETA


def plik_dziennika(kontekst: Kontekst) -> Path:
    nazwa = "zbieracz.log" if aktywna_etykieta(kontekst) == ETYKIETA_ZBIERACZA else "panel.log"
    return kontekst.dane / nazwa


def tresc_plist(kontekst: Kontekst) -> bytes:
    """Agent rusza przy starcie sesji launchd i wstaje, gdy usługa padnie."""
    log = str(kontekst.dane / ("zbieracz.log" if kontekst.tylko_zbieracz else "panel.log"))
    dane: dict[str, object] = {
        "Label": etykieta_uslugi(kontekst),
        "ProgramArguments": kontekst.polecenie_uslugi(),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ProcessType": "Background",
        "StandardOutPath": log,
        "StandardErrorPath": log,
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


def _wyladuj(kontekst: Kontekst, polecenia: Polecenia, etykieta: str) -> None:
    """Agent mógł trafić do każdej z domen (instalacja przy ekranie albo przez SSH)."""
    for domena in _domeny(kontekst):
        polecenia.uruchom(["launchctl", "bootout", f"{domena}/{etykieta}"])


def zainstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> str:
    """Zapisuje plist i ładuje agenta od nowa; poprzednią usługę (panel lub zbieracz) usuwa.

    Domena gui/<uid> istnieje tylko, gdy użytkownik jest zalogowany przy ekranie; bez niej
    (sesja SSH na Macu po restarcie) agent idzie do user/<uid>.
    """
    etykieta = etykieta_uslugi(kontekst)
    poprzednia = ETYKIETA if kontekst.tylko_zbieracz else ETYKIETA_ZBIERACZA
    stary_plik = plik_etykiety(kontekst, poprzednia)
    plik = plik_etykiety(kontekst, etykieta)
    plik.parent.mkdir(parents=True, exist_ok=True)
    kontekst.dane.mkdir(parents=True, exist_ok=True)
    plik.write_bytes(tresc_plist(kontekst))
    gui, user = _domeny(kontekst)
    przy_ekranie = polecenia.uruchom(["launchctl", "print", gui]).kod == 0
    if kontekst.tylko_zbieracz or stary_plik.exists():
        _wyladuj(kontekst, polecenia, poprzednia)
    if stary_plik.exists():
        os.remove(stary_plik)
    _wyladuj(kontekst, polecenia, etykieta)
    wymagaj(
        polecenia,
        ["launchctl", "bootstrap", gui if przy_ekranie else user, str(plik)],
        RADA_GUI if przy_ekranie else RADA_USER,
    )
    return str(plik)


def odinstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None:
    istniejace = [e for e in ETYKIETY if plik_etykiety(kontekst, e).exists()]
    for etykieta in istniejace or list(ETYKIETY):
        _wyladuj(kontekst, polecenia, etykieta)
        plik = plik_etykiety(kontekst, etykieta)
        if plik.exists():
            os.remove(plik)
