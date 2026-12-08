"""Polecenia `pulsator komputer`: dodaj, lista, zaktualizuj i usun dla zdalnych komputerów."""

import argparse
import sys
from collections.abc import Callable
from typing import Any

from pulsator.baza import Baza
from pulsator.cli_nazwy import Budowa
from pulsator.napisy import napisy
from pulsator.system import Polecenia
from pulsator.wersja import ZrodloKodu
from pulsator.zdalne import instalacja
from pulsator.zdalne.komputery import BladKomputera, lista_komputerow
from pulsator.zegar import Zegar


def dodaj_parser(pod: Any, b: Budowa) -> None:
    """Dokłada do parsera polecenie `komputer` z czterema czynnościami."""
    komputer = b.polecenie(pod, "komputer")
    czynnosci = b.podpolecenia(komputer, "czynnosc_komputera", True, "czynnosc")
    dodaj = b.polecenie(czynnosci, "dodaj", "komputer_dodaj", komputera=True)
    dodaj.add_argument("adres", metavar=b.metavar("adres"), help=b.pomoc("adres"))
    b.flaga(
        dodaj,
        "--nazwa",
        default=None,
        metavar=b.metavar("nazwa").upper(),
        help=b.pomoc("nazwa_komputera"),
    )
    b.polecenie(czynnosci, "lista", "komputer_lista", komputera=True)
    zaktualizuj = b.polecenie(czynnosci, "zaktualizuj", "komputer_zaktualizuj", komputera=True)
    zaktualizuj.add_argument("nazwa", metavar=b.metavar("nazwa"), help=b.pomoc("nazwa"))
    usun = b.polecenie(czynnosci, "usun", "komputer_usun", komputera=True)
    usun.add_argument("nazwa", metavar=b.metavar("nazwa"), help=b.pomoc("nazwa"))
    b.flaga(usun, "--odinstaluj", action="store_true", help=b.pomoc("odinstaluj_zdalnie"))


def _postep(linia: str) -> None:
    print(linia, flush=True)


def _lista(baza: Baza) -> None:
    n = napisy()
    wpisy = lista_komputerow(baza)
    if not wpisy:
        print(n["komputer_lista_pusta"])
    for k in wpisy:
        pola = {
            "nazwa": k.nazwa,
            "adres": k.adres_ssh,
            "system": k.system or "?",
            "wersja": k.wersja or "?",
            "commit": k.commit or n["wersja_commit_nieznany"],
            "odczyt": k.ostatni_odczyt or "-",
        }
        wiersz = n["komputer_lista_wiersz"]
        for nazwa, wartosc in pola.items():
            wiersz = wiersz.replace("{" + nazwa + "}", wartosc)
        print(wiersz)


def wykonaj(
    arg: argparse.Namespace,
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    zrodlo: Callable[[], ZrodloKodu],
) -> int:
    """Wykonuje czynność; kroki idą na stdout po jednej linii, błąd na stderr z kodem 1."""
    czynnosc = arg.czynnosc_komputera
    try:
        if czynnosc == "lista":
            _lista(baza)
        elif czynnosc == "dodaj":
            instalacja.dodaj(
                baza, polecenia, zegar.teraz(), zrodlo(), arg.adres, arg.nazwa, _postep
            )
        elif czynnosc == "zaktualizuj":
            instalacja.zaktualizuj(baza, polecenia, zegar.teraz(), zrodlo(), arg.nazwa, _postep)
        else:
            instalacja.usun(baza, polecenia, arg.nazwa, arg.odinstaluj, _postep)
    except BladKomputera as blad:
        print(blad, file=sys.stderr)
        return 1
    return 0


def wykonaj_na_bazie(
    arg: argparse.Namespace,
    otworz_baze: Callable[[], Baza],
    polecenia: Polecenia,
    zegar: Zegar,
    zrodlo_pakietu: Callable[[Polecenia], ZrodloKodu],
) -> int:
    """Otwiera bazę tego komputera, wykonuje czynność i zawsze zamyka bazę."""
    baza = otworz_baze()
    try:
        return wykonaj(arg, baza, polecenia, zegar, lambda: zrodlo_pakietu(polecenia))
    finally:
        baza.zamknij()
