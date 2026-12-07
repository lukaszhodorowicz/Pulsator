"""Polecenia `pulsator komputer`: dodaj, lista, zaktualizuj i usun dla zdalnych komputerów."""

import argparse
import sys
from collections.abc import Callable
from typing import Any

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.system import Polecenia
from pulsator.wersja import ZrodloKodu
from pulsator.zdalne import instalacja
from pulsator.zdalne.komputery import BladKomputera, lista_komputerow
from pulsator.zegar import Zegar


def dodaj_parser(pod: Any) -> None:
    """Dokłada do parsera polecenie `komputer` z czterema czynnościami."""
    komputer = pod.add_parser(
        "komputer", help="zdalne komputery z Pulsatorem obsługiwane przez SSH"
    )
    czynnosci = komputer.add_subparsers(dest="czynnosc_komputera", required=True)
    dodaj = czynnosci.add_parser(
        "dodaj", help="instaluje Pulsatora na komputerze pod adresem SSH i dodaje go do listy"
    )
    dodaj.add_argument("adres", help="nazwa z ~/.ssh/config albo użytkownik@host")
    dodaj.add_argument("--nazwa", default=None, help="nazwa komputera w panelu (domyślnie host)")
    czynnosci.add_parser("lista", help="wypisuje dodane komputery")
    zaktualizuj = czynnosci.add_parser(
        "zaktualizuj", help="instaluje tam wersję z tego komputera, gdy commit się różni"
    )
    zaktualizuj.add_argument("nazwa")
    usun = czynnosci.add_parser("usun", help="wypisuje komputer z listy")
    usun.add_argument("nazwa")
    usun.add_argument(
        "--odinstaluj",
        action="store_true",
        help="najpierw woła tam `pulsator odinstaluj` (dane tam zostają)",
    )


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
