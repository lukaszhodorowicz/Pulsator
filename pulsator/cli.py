"""Punkt wejścia pulsator z podpoleceniami panel, uruchom, zainstaluj i odinstaluj."""

import argparse
import getpass
import sys

import uvicorn

from pulsator import instalacja
from pulsator.baza import Baza
from pulsator.nakladka import limit_s, uruchom_automat
from pulsator.panel import utworz_aplikacje
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.zegar import SystemowyZegar

uruchom_serwer = uvicorn.run
otworz_baze = Baza
kontekst_instalacji = instalacja.kontekst_systemu
pytaj_o_haslo = getpass.getpass


def polecenia_systemu() -> Polecenia:
    return SystemowePolecenia()


def parser_polecen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulsator", description="Monitor automatów w tle i automaty ze skilli Claude Code."
    )
    pod = parser.add_subparsers(dest="polecenie", required=True)
    panel = pod.add_parser("panel", help="uruchamia serwer panelu")
    panel.add_argument("--host", default="127.0.0.1")
    panel.add_argument("--port", type=int, default=8765)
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


def _instalacja(arg: argparse.Namespace) -> int:
    baza = otworz_baze()
    try:
        if arg.polecenie == "odinstaluj":
            instalacja.odinstaluj(kontekst_instalacji(), polecenia_systemu(), baza)
            print("Pulsator odinstalowany; dane i hasło zostały w " + str(baza.sciezka))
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
        uruchom_serwer(utworz_aplikacje(), host=arg.host, port=arg.port)
        return 0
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
