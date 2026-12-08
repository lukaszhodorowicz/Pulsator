"""Polecenia `pulsator zainstaluj` i `pulsator odinstaluj`: usługa panelu i wydruk wyniku."""

import argparse
import json
import os
import sys
from collections.abc import Callable

from pulsator import instalacja
from pulsator.baza import Baza
from pulsator.cli_nazwy import Budowa
from pulsator.instalacja.pelna import Wynik, zainstaluj_i_sprawdz
from pulsator.instalacja.porzadki import (
    BladPorzadkow,
    odinstaluj_z_porzadkami,
    wydruk,
    wydruk_bledu,
)
from pulsator.napisy import napisy
from pulsator.napisy.jezyk import ZMIENNA, jezyk_instalacji
from pulsator.system import Polecenia
from pulsator.wersja import Wersja
from pulsator.zegar import Zegar


def dodaj_flage_jezyka(parser: argparse.ArgumentParser, b: Budowa) -> None:
    """Flaga, z którą startuje usługa: język tylko z katalogu danych, bez PULSATOR_LANG."""
    parser.add_argument(
        instalacja.FLAGA_JEZYKA_Z_DANYCH, action="store_true", help=b.pomoc("jezyk_z_danych")
    )


def jezyk_uslugi(arg: argparse.Namespace) -> None:
    """Z flagą usługi usuwa PULSATOR_LANG z procesu, niezależnie od środowiska usługi w systemie."""
    if getattr(arg, "jezyk_z_danych", False):
        os.environ.pop(ZMIENNA, None)


def wykonaj(
    arg: argparse.Namespace,
    baza: Baza,
    kontekst_instalacji: Callable[..., instalacja.Kontekst],
    polecenia: Polecenia,
    zegar: Zegar,
    pytaj: Callable[[str], str],
    czekaj: Callable[[float], None],
    wersja: Callable[[], Wersja],
) -> int:
    """Instaluje albo odinstalowuje; błąd idzie na stderr z kodem 1, baza zawsze zamknięta."""
    try:
        if arg.polecenie == "odinstaluj":
            return _odinstaluj(kontekst_instalacji(), polecenia, baza, zegar)
        kontekst = kontekst_instalacji(arg.host, arg.port)
        jezyk_instalacji(getattr(arg, "jezyk", None), kontekst.dane)
        wynik = zainstaluj_i_sprawdz(kontekst, polecenia, baza, zegar, pytaj, czekaj, arg.zdalny)
    except instalacja.BladInstalacji as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        baza.zamknij()
    for linia in wynik.komunikaty:
        print(linia)
    port = wynik.kontekst.port
    if not arg.zdalny:
        print(napisy()["cli_zainstalowany"].format(gdzie=wynik.gdzie, port=port))
        return 0
    return _wynik_zdalny(wynik, wersja())


def _odinstaluj(
    kontekst: instalacja.Kontekst, polecenia: Polecenia, baza: Baza, zegar: Zegar
) -> int:
    """Porządki w harmonogramach, potem usługa; nieudane porządki zostawiają usługę (S48)."""
    try:
        wynik = odinstaluj_z_porzadkami(kontekst, polecenia, baza, zegar)
    except BladPorzadkow as blad:
        print("\n".join(wydruk_bledu(blad)), file=sys.stderr)
        return 1
    for linia in wydruk(wynik):
        print(linia)
    print(napisy()["cli_odinstalowany"].format(katalog=baza.sciezka.parent))
    return 0


def _wynik_zdalny(wynik: Wynik, wersja: Wersja) -> int:
    """Opis dla człowieka, a w ostatniej linii JSON dla Pulsatora, który instalował przez SSH."""
    kontekst = wynik.kontekst
    print(napisy()["cli_zainstalowany_zdalnie"].format(gdzie=wynik.gdzie))
    opis = {
        "wersja": wersja.numer,
        "commit": wersja.commit,
        "system": kontekst.system,
        "maszyna": kontekst.maszyna,
        "komunikaty": wynik.komunikaty,
    }
    print(json.dumps(opis, ensure_ascii=False))
    return 0
