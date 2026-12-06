"""Punkt wejścia pulsator z podpoleceniami panel, haslo, uruchom, zainstaluj i odinstaluj."""

import argparse
import getpass
import sys

import uvicorn

from pulsator import instalacja
from pulsator.baza import Baza
from pulsator.dostep import (
    DOMYSLNY_HOST,
    DOMYSLNY_PORT,
    MIN_DLUGOSC_HASLA,
    BrakHasla,
    Dostep,
    sciezka_ustawien,
    ustaw_haslo,
)
from pulsator.harmonogram import Harmonogram, domyslny_harmonogram, sciezka_pulsatora
from pulsator.nakladka import limit_s, uruchom_automat
from pulsator.panel import utworz_aplikacje
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.wersja import opis_wersji, ustal_wersje
from pulsator.zegar import SystemowyZegar

uruchom_serwer = uvicorn.run
otworz_baze = Baza
pobierz_haslo = getpass.getpass
kontekst_instalacji = instalacja.kontekst_systemu
pytaj_o_haslo = getpass.getpass
BRAK_HASLA = (
    "Panel nie wystartuje bez hasła. Ustaw je poleceniem:\n"
    "    pulsator haslo\n"
    "a potem uruchom ponownie: pulsator panel"
)


def polecenia_systemu() -> Polecenia:
    return SystemowePolecenia()


def harmonogram_systemu(polecenia: Polecenia) -> Harmonogram:
    """Harmonogram tego systemu dla automatów zakładanych i sterowanych przez panel."""
    return domyslny_harmonogram(
        polecenia=polecenia,
        zegar=SystemowyZegar(),
        polecenie_pulsatora=sciezka_pulsatora(),
    )


class PokazWersje(argparse.Action):
    """--version: wersję ustala dopiero po podaniu opcji, żeby inne polecenia nie wołały gita."""

    def __init__(self, option_strings: list[str], dest: str, **_: object) -> None:
        super().__init__(
            option_strings,
            dest,
            nargs=0,
            default=argparse.SUPPRESS,
            help="wypisuje wersję Pulsatora (numer, commit, data commita) i kończy",
        )

    def __call__(self, parser: argparse.ArgumentParser, *_: object) -> None:
        print(opis_wersji(ustal_wersje(polecenia_systemu())))
        parser.exit()


def parser_polecen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulsator", description="Monitor automatów w tle i automaty ze skilli Claude Code."
    )
    parser.add_argument("--version", action=PokazWersje)
    pod = parser.add_subparsers(dest="polecenie", required=True)
    panel = pod.add_parser("panel", help="uruchamia serwer panelu")
    panel.add_argument(
        "--host", default=DOMYSLNY_HOST, help="adres nasłuchu (domyślnie wszystkie adresy)"
    )
    panel.add_argument("--port", type=int, default=DOMYSLNY_PORT)
    pod.add_parser("haslo", help="ustawia albo zmienia hasło panelu")
    uruchom = pod.add_parser("uruchom", help="nakładka przebiegu automatu")
    uruchom.add_argument("id", help="identyfikator automatu")
    uruchom.add_argument(
        "--limit-min",
        type=float,
        default=None,
        help="limit czasu przebiegu w minutach (domyślnie z ustawień, inaczej 60)",
    )
    zainstaluj = pod.add_parser(
        "zainstaluj", help="zakłada usługę panelu startującą z maszyną; pyta o hasło panelu"
    )
    zainstaluj.add_argument("--host", default=instalacja.DOMYSLNY_HOST)
    zainstaluj.add_argument("--port", type=int, default=instalacja.DOMYSLNY_PORT)
    pod.add_parser("odinstaluj", help="usuwa usługę panelu i autostart; dane zostają")
    return parser


def ustaw_haslo_panelu() -> int:
    """Pyta dwa razy o hasło i zapisuje jego skrót w pliku ustawień w katalogu danych."""
    haslo = pobierz_haslo("Nowe hasło panelu: ")
    if len(haslo) < MIN_DLUGOSC_HASLA:
        print(f"Hasło musi mieć co najmniej {MIN_DLUGOSC_HASLA} znaków.", file=sys.stderr)
        return 1
    if pobierz_haslo("Powtórz hasło: ") != haslo:
        print("Hasła się różnią, nic nie zmieniłem.", file=sys.stderr)
        return 1
    plik = ustaw_haslo(haslo, sciezka_ustawien())
    print(f"Hasło ustawione (skrót w {plik}). Uruchom: pulsator panel")
    return 0


def uruchom_panel(host: str, port: int) -> int:
    zegar = SystemowyZegar()
    try:
        dostep = Dostep.z_pliku(zegar, sciezka_ustawien())
    except BrakHasla:
        print(BRAK_HASLA, file=sys.stderr)
        return 1
    polecenia = polecenia_systemu()
    aplikacja = utworz_aplikacje(
        zegar=zegar,
        dostep=dostep,
        polecenia=polecenia,
        harmonogram=harmonogram_systemu(polecenia),
    )
    uruchom_serwer(aplikacja, host=host, port=port)
    return 0


def _instalacja(arg: argparse.Namespace) -> int:
    baza = otworz_baze()
    try:
        if arg.polecenie == "odinstaluj":
            instalacja.odinstaluj(kontekst_instalacji(), polecenia_systemu(), baza)
            print("Pulsator odinstalowany; dane i hasło zostały w " + str(baza.sciezka.parent))
            return 0
        kontekst = kontekst_instalacji(arg.host, arg.port)
        gdzie = instalacja.zainstaluj(kontekst, polecenia_systemu(), baza, pytaj_o_haslo)
    except instalacja.BladInstalacji as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        baza.zamknij()
    print(f"Pulsator zainstalowany ({gdzie}). Panel: http://<adres komputera>:{kontekst.port}")
    return 0


def main(argumenty: list[str] | None = None) -> int:
    arg = parser_polecen().parse_args(argumenty)
    if arg.polecenie == "panel":
        return uruchom_panel(arg.host, arg.port)
    if arg.polecenie == "haslo":
        return ustaw_haslo_panelu()
    if arg.polecenie in ("zainstaluj", "odinstaluj"):
        return _instalacja(arg)
    baza = otworz_baze()
    try:
        zwrot = uruchom_automat(
            baza, polecenia_systemu(), SystemowyZegar(), arg.id, limit_s(baza, arg.limit_min)
        )
    finally:
        baza.zamknij()
    if zwrot.powod:
        print(zwrot.powod, file=sys.stderr)
    return 0 if zwrot.wynik == "udany" else 1
