"""Punkt wejścia pulsator: panel, haslo, uruchom, instalacja, komputer oraz polecenia JSON."""

import argparse
import getpass
import json
import sys
import time
from collections.abc import Mapping
from pathlib import Path

import uvicorn

from pulsator import cli_instalacja, cli_komputer, cli_zbiorcze, instalacja, kondycja, tlo
from pulsator.baza import Baza
from pulsator.cli_parser import rozbierz
from pulsator.dostep import (
    MIN_DLUGOSC_HASLA,
    BrakHasla,
    Dostep,
    sciezka_ustawien,
    ustaw_haslo,
)
from pulsator.harmonogram import Harmonogram, domyslny_harmonogram, sciezka_pulsatora
from pulsator.nakladka import limit_s, uruchom_automat
from pulsator.napisy import napisy
from pulsator.operacje import (
    BladOperacji,
    pobierz_skille,
    pobierz_stan,
    pobierz_szczegoly,
    utworz_automat,
    wykonaj_akcje,
)
from pulsator.panel import utworz_aplikacje
from pulsator.panel.leniwy_harmonogram import LeniwyHarmonogram
from pulsator.sterowanie import Sterownik, domyslne_sterowniki
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.wersja import opis_wersji, ustal_wersje, zrodlo_kodu
from pulsator.zegar import SystemowyZegar, Zegar

uruchom_serwer = uvicorn.run
# Panel pyta o stan co 30 s. Serwer trzyma bezczynne połączenie dłużej niż ten odstęp, żeby nie
# zamykał go między zapytaniami: Safari nie ponawia POST wysłanego na zamykane połączenie.
UTRZYMANIE_POLACZENIA_S = 75
otworz_baze = Baza
pobierz_haslo = getpass.getpass
kontekst_instalacji = instalacja.kontekst_systemu
pytaj_o_haslo = getpass.getpass
czekaj = time.sleep
zrodlo_pakietu = zrodlo_kodu
zrodla_systemu = tlo.domyslne_zrodla


def polecenia_systemu() -> Polecenia:
    return SystemowePolecenia()


def zegar_systemu() -> Zegar:
    return SystemowyZegar()


def harmonogram_systemu(polecenia: Polecenia, katalog_kopii: Path | None = None) -> Harmonogram:
    """Harmonogram tego systemu dla automatów zakładanych i sterowanych przez panel."""
    return domyslny_harmonogram(
        polecenia=polecenia,
        zegar=zegar_systemu(),
        katalog_kopii=katalog_kopii,
        polecenie_pulsatora=sciezka_pulsatora(),
    )


def sterowniki_systemu(
    baza: Baza, polecenia: Polecenia, zegar: Zegar, program: str
) -> Mapping[str, Sterownik]:
    """Sterowniki źródeł tego systemu z leniwym harmonogramem (bez zapisu bez akcji)."""
    harmonogram = LeniwyHarmonogram(
        lambda: domyslny_harmonogram(
            polecenia=polecenia,
            zegar=zegar,
            katalog_kopii=baza.sciezka.parent / "kopie-crontab",
            polecenie_pulsatora=program,
        )
    )
    return domyslne_sterowniki(
        polecenia, zegar, harmonogram, program, katalog_danych=baza.sciezka.parent
    )


def _drukuj_json(dane: object) -> None:
    print(json.dumps(dane, ensure_ascii=False))


def ustaw_haslo_panelu() -> int:
    """Pyta dwa razy o hasło i zapisuje jego skrót w pliku ustawień w katalogu danych."""
    n = napisy()
    haslo = pobierz_haslo(n["cli_haslo_nowe"])
    if len(haslo) < MIN_DLUGOSC_HASLA:
        print(n["cli_haslo_za_krotkie"].format(ile=MIN_DLUGOSC_HASLA), file=sys.stderr)
        return 1
    if pobierz_haslo(n["cli_haslo_powtorz"]) != haslo:
        print(n["cli_hasla_rozne"], file=sys.stderr)
        return 1
    plik = ustaw_haslo(haslo, sciezka_ustawien())
    print(n["cli_haslo_ustawione"].format(plik=plik))
    return 0


def uruchom_panel(host: str, port: int) -> int:
    zegar = zegar_systemu()
    try:
        dostep = Dostep.z_pliku(zegar, sciezka_ustawien())
    except BrakHasla:
        print(napisy()["cli_brak_hasla"], file=sys.stderr)
        return 1
    polecenia = polecenia_systemu()
    aplikacja = utworz_aplikacje(
        zegar=zegar,
        dostep=dostep,
        polecenia=polecenia,
        harmonogram=harmonogram_systemu(polecenia),
    )
    uruchom_serwer(aplikacja, host=host, port=port, timeout_keep_alive=UTRZYMANIE_POLACZENIA_S)
    return 0


def uruchom_zbieracz() -> int:
    """Uruchamia pętlę zbieracza i odczytu bez serwera WWW i bez otwierania portu."""
    zegar = zegar_systemu()
    polecenia = polecenia_systemu()
    return tlo.uruchom_zbieracz(
        otworz_baze(), polecenia, zegar, sciezka_pulsatora(), zrodla_systemu(zegar, polecenia)
    )


def _instalacja(arg: argparse.Namespace) -> int:
    polecenia = polecenia_systemu()
    return cli_instalacja.wykonaj(
        arg,
        otworz_baze(),
        kontekst_instalacji,
        polecenia,
        zegar_systemu(),
        pytaj_o_haslo,
        czekaj,
        lambda: ustal_wersje(polecenia),
    )


def _polecenie_json(arg: argparse.Namespace) -> int:
    """Obsługuje `stan`, `automat`, `akcja`, `skille` i `nowy`: zawsze zwraca JSON na stdout."""
    if arg.polecenie == "skille":
        _drukuj_json(pobierz_skille())
        return 0
    zegar = zegar_systemu()
    polecenia = polecenia_systemu()
    baza = otworz_baze()
    try:
        if arg.polecenie == "stan":
            teraz = zegar.teraz()
            wynik = pobierz_stan(baza, teraz, ustal_wersje(polecenia))
            kontekst = kontekst_instalacji(instalacja.DOMYSLNY_HOST, instalacja.DOMYSLNY_PORT)
            wynik["zbieracz"] = kondycja.opis_zbieracza(baza, teraz, kontekst, polecenia)
        elif arg.polecenie == "automat":
            wynik = pobierz_szczegoly(baza, arg.id, zegar.teraz(), arg.limit, arg.pomin)
        elif arg.polecenie == "nowy":
            try:
                dane = json.loads(sys.stdin.read())
            except ValueError as blad:
                raise BladOperacji.z_klucza("nieprawidlowe_dane", 400) from blad
            harmonogram = harmonogram_systemu(polecenia, baza.sciezka.parent / "kopie-crontab")
            wynik = utworz_automat(baza, harmonogram, dane, zegar.teraz())
        else:
            program = sciezka_pulsatora()
            sterowniki = sterowniki_systemu(baza, polecenia, zegar, program)
            wynik = wykonaj_akcje(
                baza, sterowniki, polecenia, zegar, program, arg.id, arg.czynnosc, arg.grupa
            )
    except BladOperacji as blad:
        _drukuj_json({"blad": blad.komunikat})
        return 1
    finally:
        baza.zamknij()
    _drukuj_json(wynik)
    return 0


def main(argumenty: list[str] | None = None) -> int:
    parser, arg = rozbierz(argumenty)
    cli_instalacja.jezyk_uslugi(arg)
    if arg.version:
        wersja = ustal_wersje(polecenia_systemu())
        if arg.json:
            _drukuj_json({"numer": wersja.numer, "commit": wersja.commit, "data": wersja.data})
        else:
            print(opis_wersji(wersja))
        parser.exit(0)
    if not arg.polecenie:
        parser.error(napisy()["cli_wymagane_podpolecenie"])
    if arg.polecenie == "panel":
        return uruchom_panel(arg.host, arg.port)
    if arg.polecenie == "zbieraj":
        return uruchom_zbieracz()
    if arg.polecenie == "haslo":
        return ustaw_haslo_panelu()
    if arg.polecenie in ("zainstaluj", "odinstaluj"):
        return _instalacja(arg)
    if arg.polecenie in ("stan", "automat", "akcja", "skille", "nowy"):
        return _polecenie_json(arg)
    if arg.polecenie == "akcja-wszystkie":
        return cli_zbiorcze.wykonaj(
            arg, otworz_baze, polecenia_systemu(), zegar_systemu(), sciezka_pulsatora()
        )
    if arg.polecenie == "komputer":
        return cli_komputer.wykonaj_na_bazie(
            arg, otworz_baze, polecenia_systemu(), zegar_systemu(), zrodlo_pakietu
        )
    baza = otworz_baze()
    try:
        zwrot = uruchom_automat(
            baza, polecenia_systemu(), zegar_systemu(), arg.id, limit_s(baza, arg.limit_min)
        )
    finally:
        baza.zamknij()
    if zwrot.powod:
        print(zwrot.powod, file=sys.stderr)
    return 0 if zwrot.wynik == "udany" else 1
