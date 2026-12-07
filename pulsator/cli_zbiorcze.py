"""Polecenie `pulsator akcja-wszystkie sledz --json`: śledzenie wielu automatów crona naraz."""

import argparse
import json
import sys
from collections.abc import Callable
from typing import Any

from pulsator.baza import Baza
from pulsator.operacje import (
    BladOperacji,
    lista_id,
    podglad_sledzenia_wszystkich,
    sledz_wszystkie_automaty,
)
from pulsator.system import Polecenia
from pulsator.zegar import Zegar


def dodaj_parser(pod: Any) -> None:
    """Dodaje podpolecenie `akcja-wszystkie`; woła je przez SSH panel komputera głównego."""
    p = pod.add_parser(
        "akcja-wszystkie",
        help='akcja na wielu automatach naraz; listę id bierze ze stdin jako JSON {"id": [...]}',
    )
    p.add_argument("czynnosc", help="sledz: włącza śledzenie wyniku automatów z crona")
    p.add_argument(
        "--podglad",
        action="store_true",
        help="niczego nie zmienia: wypisuje, które automaty da się przepiąć, a które nie",
    )
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS)


def wykonaj(
    arg: argparse.Namespace,
    otworz_baze: Callable[[], Baza],
    polecenia: Polecenia,
    zegar: Zegar,
    program: str,
) -> int:
    """Drukuje JSON z podglądem albo wynikiem; błąd to `{"blad": ...}` i kod 1."""
    baza = otworz_baze()
    try:
        if arg.czynnosc != "sledz":
            raise BladOperacji.z_klucza("nieznana_akcja", 400)
        if arg.podglad:
            wynik = podglad_sledzenia_wszystkich(baza, polecenia)
        else:
            try:
                dane = json.loads(sys.stdin.read())
            except ValueError as blad:
                raise BladOperacji.z_klucza("nieprawidlowe_dane", 400) from blad
            wynik = sledz_wszystkie_automaty(baza, polecenia, zegar, program, lista_id(dane))
    except BladOperacji as blad:
        print(json.dumps({"blad": blad.komunikat}, ensure_ascii=False))
        return 1
    finally:
        baza.zamknij()
    print(json.dumps(wynik, ensure_ascii=False))
    return 0
