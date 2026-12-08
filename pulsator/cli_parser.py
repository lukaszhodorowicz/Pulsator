"""Parser wiersza poleceń pulsator: polskie i angielskie nazwy, pomoc w wybranym języku."""

import argparse

from pulsator import cli_instalacja, cli_komputer, cli_zbiorcze, instalacja
from pulsator.cli_nazwy import Budowa, po_polsku
from pulsator.dostep import DOMYSLNY_HOST, DOMYSLNY_PORT
from pulsator.napisy.jezyk import JEZYKI
from pulsator.szczegoly import ILE_PRZEBIEGOW


def _json_ukryty(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)


def _adres_i_port(b: Budowa, parser: argparse.ArgumentParser, host: str, port: int) -> None:
    parser.add_argument("--host", default=host, metavar="HOST", help=b.pomoc("host"))
    parser.add_argument("--port", type=int, default=port, metavar="PORT", help=b.pomoc("port"))


def _polecenia_json(b: Budowa, pod: object) -> None:
    """Polecenia `stan`, `automat`, `akcja`, `skille` i `nowy`, które wypisują JSON."""
    _json_ukryty(b.polecenie(pod, "stan"))
    automat = b.polecenie(pod, "automat")
    automat.add_argument("id", metavar=b.metavar("id"), help=b.pomoc("id"))
    automat.add_argument(
        "--limit", type=int, default=ILE_PRZEBIEGOW, metavar="LIMIT", help=b.pomoc("limit")
    )
    b.flaga(
        automat, "--pomin", type=int, default=0, metavar=b.metavar("pomin"), help=b.pomoc("pomin")
    )
    _json_ukryty(automat)
    akcja = b.polecenie(pod, "akcja")
    akcja.add_argument("id", metavar=b.metavar("id"), help=b.pomoc("id"))
    akcja.add_argument("czynnosc", metavar=b.metavar("czynnosc"), help=b.pomoc("czynnosc"))
    b.flaga(akcja, "--grupa", default=None, metavar=b.metavar("grupa"), help=b.pomoc("grupa"))
    _json_ukryty(akcja)
    _json_ukryty(b.polecenie(pod, "skille"))
    _json_ukryty(b.polecenie(pod, "nowy"))


def parser_polecen(jezyk: str | None = None) -> argparse.ArgumentParser:
    """Cały parser; bez podanego języka bierze bieżący (PULSATOR_LANG, zapisany, systemu)."""
    b = Budowa(jezyk)
    parser = b.glowny()
    parser.add_argument("--version", action="store_true", help=b.pomoc("version"))
    parser.add_argument("--json", action="store_true", help=b.pomoc("json"))
    cli_instalacja.dodaj_flage_jezyka(parser, b)
    pod = b.podpolecenia(parser, "polecenie", False, "polecenie")
    _adres_i_port(b, b.polecenie(pod, "panel"), DOMYSLNY_HOST, DOMYSLNY_PORT)
    b.polecenie(pod, "zbieraj")
    b.polecenie(pod, "haslo")
    uruchom = b.polecenie(pod, "uruchom")
    uruchom.add_argument("id", metavar=b.metavar("id"), help=b.pomoc("id"))
    b.flaga(
        uruchom,
        "--limit-min",
        type=float,
        default=None,
        metavar=b.metavar("limit_min"),
        help=b.pomoc("limit_min"),
    )
    zainstaluj = b.polecenie(pod, "zainstaluj")
    _adres_i_port(b, zainstaluj, instalacja.DOMYSLNY_HOST, instalacja.DOMYSLNY_PORT)
    b.flaga(zainstaluj, "--zdalny", action="store_true", help=b.pomoc("zdalny"))
    b.flaga(zainstaluj, "--jezyk", choices=JEZYKI, default=None, help=b.pomoc("jezyk"))
    b.polecenie(pod, "odinstaluj")
    _polecenia_json(b, pod)
    cli_komputer.dodaj_parser(pod, b)
    cli_zbiorcze.dodaj_parser(pod, b)
    return parser


def rozbierz(
    argumenty: list[str] | None = None,
) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    """Parser i argumenty z polskimi nazwami polecenia i czynności, jakkolwiek je wpisano."""
    parser = parser_polecen()
    return parser, po_polsku(parser.parse_args(argumenty))
