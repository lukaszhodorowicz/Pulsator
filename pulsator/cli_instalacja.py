"""Polecenia `pulsator zainstaluj` i `pulsator odinstaluj`: usługa panelu i wydruk wyniku."""

import argparse
import json
import sys
from collections.abc import Callable

from pulsator import instalacja
from pulsator.baza import Baza
from pulsator.dostep import sciezka_ustawien
from pulsator.instalacja.pelna import Wynik, zainstaluj_i_sprawdz
from pulsator.system import Polecenia
from pulsator.wersja import Wersja
from pulsator.zegar import Zegar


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
            instalacja.odinstaluj(kontekst_instalacji(), polecenia, baza)
            print("Pulsator odinstalowany; dane i hasło zostały w " + str(baza.sciezka.parent))
            return 0
        host = instalacja.HOST_LOKALNY if arg.zdalny else arg.host
        kontekst = kontekst_instalacji(host, arg.port)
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
        print(f"Pulsator zainstalowany ({wynik.gdzie}). Panel: http://<adres komputera>:{port}")
        return 0
    return _wynik_zdalny(wynik, wersja())


def _wynik_zdalny(wynik: Wynik, wersja: Wersja) -> int:
    """Opis dla człowieka, a w ostatniej linii JSON dla Pulsatora, który instalował przez SSH."""
    kontekst = wynik.kontekst
    adres = f"{kontekst.host}:{kontekst.port}"
    print(f"Pulsator zainstalowany ({wynik.gdzie}). Panel tylko lokalnie: {adres}")
    plik = sciezka_ustawien(kontekst.dane)
    print(f"Skrót hasła panelu leży w {plik}; własne hasło ustawisz poleceniem: pulsator haslo")
    opis = {
        "wersja": wersja.numer,
        "commit": wersja.commit,
        "system": kontekst.system,
        "maszyna": kontekst.maszyna,
        "port": kontekst.port,
        "komunikaty": wynik.komunikaty,
    }
    print(json.dumps(opis, ensure_ascii=False))
    return 0
