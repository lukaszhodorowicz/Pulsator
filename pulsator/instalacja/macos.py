"""macOS: LaunchAgent z RunAtLoad i KeepAlive, który trzyma panel przy życiu."""

import os
import plistlib
from pathlib import Path

from pulsator.baza import Baza
from pulsator.instalacja import BladInstalacji, Czekaj, Kontekst, blad_polecenia
from pulsator.system import Polecenia, WynikPolecenia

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


RADA_GUI = "Powtórz: {polecenie}"
RADA_USER = (
    "Nikt nie jest zalogowany przy ekranie tego Maca, a launchd odmówił także w domenie"
    " użytkownika. Zaloguj się przy ekranie i powtórz: {polecenie}"
)
LIMIT_WYLADOWANIA_S = 15.0
ODSTEP_WYLADOWANIA_S = 0.2
POWTORKI_BOOTSTRAPU = 3
ODSTEP_BOOTSTRAPU_S = 1.0
# 5 (Input/output error) i 37 (Operation already in progress): launchd jeszcze sprząta starą usługę.
KODY_PRZEJSCIOWE = (5, 37)


def polecenie_instalacji(kontekst: Kontekst) -> str:
    """Polecenie, które zakłada tę samą usługę jeszcze raz (zdalny komputer: sam zbieracz)."""
    return "pulsator zainstaluj --zdalny" if kontekst.tylko_zbieracz else "pulsator zainstaluj"


def _domeny(kontekst: Kontekst) -> list[str]:
    return [f"gui/{kontekst.uid}", f"user/{kontekst.uid}"]


def _zaladowana(kontekst: Kontekst, polecenia: Polecenia, etykieta: str) -> bool:
    """Czy launchd ma jeszcze usługę o tej etykiecie w którejś z domen."""
    return any(
        polecenia.uruchom(["launchctl", "print", f"{domena}/{etykieta}"]).kod == 0
        for domena in _domeny(kontekst)
    )


def _wyladuj(
    kontekst: Kontekst, polecenia: Polecenia, etykieta: str, czekaj: Czekaj | None = None
) -> None:
    """Agent mógł trafić do każdej z domen (instalacja przy ekranie albo przez SSH).

    Bootout wraca, zanim stary proces się zamknie; z `czekaj` odpytuję launchd do 15 s,
    aż usługa zniknie z obu domen, bo bootstrap w trakcie usuwania kończy się błędem.
    """
    for domena in _domeny(kontekst):
        polecenia.uruchom(["launchctl", "bootout", f"{domena}/{etykieta}"])
    if czekaj is None:
        return
    for _ in range(round(LIMIT_WYLADOWANIA_S / ODSTEP_WYLADOWANIA_S)):
        if not _zaladowana(kontekst, polecenia, etykieta):
            return
        czekaj(ODSTEP_WYLADOWANIA_S)


def _przejsciowy(wynik: WynikPolecenia) -> bool:
    opis = wynik.blad or wynik.wyjscie
    return wynik.kod in KODY_PRZEJSCIOWE or (
        wynik.kod != 0 and any(f"Bootstrap failed: {kod}:" in opis for kod in KODY_PRZEJSCIOWE)
    )


def _zaladuj(
    kontekst: Kontekst, polecenia: Polecenia, domena: str, plik: Path, rada: str, czekaj: Czekaj
) -> None:
    """Bootstrap z powtórką przy błędzie 5 albo 37 i dowodem, że launchd ma usługę."""
    bootstrap = ["launchctl", "bootstrap", domena, str(plik)]
    wynik = polecenia.uruchom(bootstrap)
    for _ in range(POWTORKI_BOOTSTRAPU):
        if not _przejsciowy(wynik):
            break
        czekaj(ODSTEP_BOOTSTRAPU_S)
        wynik = polecenia.uruchom(bootstrap)
    if wynik.kod != 0:
        raise blad_polecenia(bootstrap, wynik, rada)
    cel = f"{domena}/{etykieta_uslugi(kontekst)}"
    wynik = polecenia.uruchom(["launchctl", "print", cel])
    if wynik.kod != 0:
        raise BladInstalacji(
            f"Po launchctl bootstrap usługi {cel} nie ma w launchd"
            f" (launchctl print zwraca kod {wynik.kod}).\n{rada}"
        )


def zainstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza, czekaj: Czekaj) -> str:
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
        _wyladuj(kontekst, polecenia, poprzednia, czekaj)
    if stary_plik.exists():
        os.remove(stary_plik)
    _wyladuj(kontekst, polecenia, etykieta, czekaj)
    rada = (RADA_GUI if przy_ekranie else RADA_USER).replace(
        "{polecenie}", polecenie_instalacji(kontekst)
    )
    _zaladuj(kontekst, polecenia, gui if przy_ekranie else user, plik, rada, czekaj)
    return str(plik)


def odinstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None:
    istniejace = [e for e in ETYKIETY if plik_etykiety(kontekst, e).exists()]
    for etykieta in istniejace or list(ETYKIETY):
        _wyladuj(kontekst, polecenia, etykieta)
        plik = plik_etykiety(kontekst, etykieta)
        if plik.exists():
            os.remove(plik)
