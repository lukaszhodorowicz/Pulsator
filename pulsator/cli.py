"""Punkt wejścia pulsator: panel, haslo, uruchom, instalacja, komputer oraz polecenia JSON."""

import argparse
import getpass
import json
import sys
from collections.abc import Mapping
from pathlib import Path

import uvicorn

from pulsator import cli_komputer, instalacja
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
from pulsator.szczegoly import ILE_PRZEBIEGOW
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
zrodlo_pakietu = zrodlo_kodu
BRAK_HASLA = (
    "Panel nie wystartuje bez hasła. Ustaw je poleceniem:\n"
    "    pulsator haslo\n"
    "a potem uruchom ponownie: pulsator panel"
)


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


def parser_polecen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulsator", description="Monitor automatów w tle i automaty ze skilli Claude Code."
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="wypisuje wersję Pulsatora (numer, commit, data commita) i kończy",
    )
    parser.add_argument("--json", action="store_true", help="wydruk w formacie JSON")
    pod = parser.add_subparsers(dest="polecenie", required=False)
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
    zainstaluj.add_argument(
        "--zdalny",
        action="store_true",
        help="instalacja przez SSH: panel tylko na 127.0.0.1, hasło losowane bez pytania, "
        "na końcu linia JSON z wersją",
    )
    pod.add_parser("odinstaluj", help="usuwa usługę panelu i autostart; dane zostają")
    stan = pod.add_parser("stan", help="wypisuje bieżący stan automatów jako JSON")
    stan.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    automat = pod.add_parser("automat", help="wypisuje szczegóły pojedynczego automatu jako JSON")
    automat.add_argument("id", help="identyfikator automatu")
    automat.add_argument("--limit", type=int, default=ILE_PRZEBIEGOW)
    automat.add_argument("--pomin", type=int, default=0)
    automat.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    akcja = pod.add_parser("akcja", help="wykonuje akcję na pojedynczym automacie")
    akcja.add_argument("id", help="identyfikator automatu")
    akcja.add_argument("czynnosc", help="uruchom, wstrzymaj, wznow, usun, sledz, ...")
    akcja.add_argument("--grupa", default=None, help="docelowa nazwa grupy dla akcji grupa")
    akcja.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    skille = pod.add_parser("skille", help="wypisuje listę skilli tego komputera jako JSON")
    skille.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    nowy = pod.add_parser("nowy", help="zakłada automat ze skilla z danych JSON ze stdin")
    nowy.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    cli_komputer.dodaj_parser(pod)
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
    zegar = zegar_systemu()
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
    uruchom_serwer(aplikacja, host=host, port=port, timeout_keep_alive=UTRZYMANIE_POLACZENIA_S)
    return 0


def _instalacja(arg: argparse.Namespace) -> int:
    baza = otworz_baze()
    try:
        if arg.polecenie == "odinstaluj":
            instalacja.odinstaluj(kontekst_instalacji(), polecenia_systemu(), baza)
            print("Pulsator odinstalowany; dane i hasło zostały w " + str(baza.sciezka.parent))
            return 0
        host = instalacja.HOST_LOKALNY if arg.zdalny else arg.host
        kontekst = kontekst_instalacji(host, arg.port)
        polecenia = polecenia_systemu()
        gdzie = instalacja.zainstaluj(kontekst, polecenia, baza, pytaj_o_haslo, arg.zdalny)
    except instalacja.BladInstalacji as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        baza.zamknij()
    if not arg.zdalny:
        print(f"Pulsator zainstalowany ({gdzie}). Panel: http://<adres komputera>:{kontekst.port}")
        return 0
    return _wynik_zdalny(kontekst, polecenia, gdzie)


def _wynik_zdalny(kontekst: instalacja.Kontekst, polecenia: Polecenia, gdzie: str) -> int:
    """Opis dla człowieka, a w ostatniej linii JSON dla Pulsatora, który instalował przez SSH."""
    adres = f"{kontekst.host}:{kontekst.port}"
    print(f"Pulsator zainstalowany ({gdzie}). Panel tylko lokalnie: {adres}")
    plik = sciezka_ustawien(kontekst.dane)
    print(f"Skrót hasła panelu leży w {plik}; własne hasło ustawisz poleceniem: pulsator haslo")
    wersja = ustal_wersje(polecenia)
    opis = {
        "wersja": wersja.numer,
        "commit": wersja.commit,
        "system": kontekst.system,
        "maszyna": kontekst.maszyna,
    }
    print(json.dumps(opis, ensure_ascii=False))
    return 0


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
            wynik = pobierz_stan(baza, zegar.teraz(), ustal_wersje(polecenia))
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
    parser = parser_polecen()
    arg = parser.parse_args(argumenty)
    if arg.version:
        wersja = ustal_wersje(polecenia_systemu())
        if arg.json:
            _drukuj_json({"numer": wersja.numer, "commit": wersja.commit, "data": wersja.data})
        else:
            print(opis_wersji(wersja))
        parser.exit(0)
    if not arg.polecenie:
        parser.error("wymagane podpolecenie")
    if arg.polecenie == "panel":
        return uruchom_panel(arg.host, arg.port)
    if arg.polecenie == "haslo":
        return ustaw_haslo_panelu()
    if arg.polecenie in ("zainstaluj", "odinstaluj"):
        return _instalacja(arg)
    if arg.polecenie in ("stan", "automat", "akcja", "skille", "nowy"):
        return _polecenie_json(arg)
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
