"""Równoległe odpytywanie zdalnych komputerów przez SSH oraz zdalne szczegóły i akcje."""

import asyncio
import json
import logging
from collections.abc import Sequence
from typing import Any

from pulsator.baza import Baza
from pulsator.kondycja import powod_bez_danych
from pulsator.napisy import napisy
from pulsator.operacje import BladOperacji
from pulsator.system import Polecenia
from pulsator.zdalne.komputery import Komputer, lista_komputerow, zapisz_blad, zapisz_odczyt
from pulsator.zdalne.ssh import BladAdresuSsh, WynikSsh, uruchom_pulsator
from pulsator.zegar import Zegar

ODSTEP_ZDALNYCH_S = 60.0
LIMIT_ODCZYTU_S = 20.0
KLUCZE_BLEDU_400 = (
    "pusta_nazwa_grupy",
    "nieznana_akcja",
    "sledz_tylko_cron",
    "nieprawidlowe_dane",
    "blad_brak_skilla",
    "blad_poziomu_zgody",
    "blad_pory_nieprawidlowa",
    "blad_pory_tryb",
    "blad_pory_godzina",
    "blad_pory_jednostka",
    "blad_pory_co",
    "blad_pory_co_min",
    "blad_pory_co_godz",
    "blad_pory_dni_puste",
    "blad_pory_dzien",
)
log = logging.getLogger(__name__)


def _kod_dla_bledu(komunikat: str) -> int:
    """Dobiera kod HTTP dla znanego komunikatu błędu zwróconego przez zdalny Pulsator."""
    n = napisy()
    if komunikat in (n["automat_nieznany"], n["nie_znaleziono_automatu"]):
        return 404
    if komunikat == n["usun_najpierw_wstrzymaj"]:
        return 409
    if komunikat in {n[k] for k in KLUCZE_BLEDU_400}:
        return 400
    if komunikat == n["nie_zaimplementowane"]:
        return 501
    return 502


def _blad_z_wyniku(wynik: WynikSsh) -> tuple[str, int]:
    """Wyciąga treść błędu i kod HTTP z nieudanego wywołania zdalnego Pulsatora."""
    n = napisy()
    if wynik.przekroczony_czas:
        return n["zdalny_przekroczony_czas"], 502
    if wynik.stdout.strip():
        try:
            dane = json.loads(wynik.stdout)
        except ValueError:
            dane = None
        if isinstance(dane, dict) and isinstance(dane.get("blad"), str) and dane["blad"].strip():
            komunikat = dane["blad"].strip()
            return komunikat, _kod_dla_bledu(komunikat)
    if wynik.stderr.strip():
        return wynik.stderr.strip(), 502
    return n["zdalny_blad_polaczenia"].format(kod=wynik.kod), 502


def _wywolaj_json(
    polecenia: Polecenia,
    adres_ssh: str,
    argumenty: Sequence[str],
    limit_s: float = LIMIT_ODCZYTU_S,
    wejscie: str | None = None,
) -> dict[str, Any]:
    """Woła zdalny Pulsator przez SSH i zwraca sparsowany obiekt JSON albo zgłasza BladOperacji."""
    try:
        wynik = uruchom_pulsator(polecenia, adres_ssh, argumenty, limit_s=limit_s, wejscie=wejscie)
    except BladAdresuSsh as blad:
        raise BladOperacji(str(blad), 502) from blad
    if wynik.przekroczony_czas or wynik.kod != 0:
        komunikat, kod_http = _blad_z_wyniku(wynik)
        raise BladOperacji(komunikat, kod_http)
    try:
        dane = json.loads(wynik.stdout)
    except ValueError as blad:
        raise BladOperacji.z_klucza("zdalny_zly_json", 502) from blad
    if not isinstance(dane, dict):
        raise BladOperacji.z_klucza("zdalny_zly_json", 502)
    return dane


def pobierz_szczegoly_zdalne(
    polecenia: Polecenia,
    komputer: Komputer,
    automat_id: str,
    limit: int,
    pomin: int,
    limit_s: float = LIMIT_ODCZYTU_S,
) -> dict[str, Any]:
    """Woła `pulsator automat <id> --limit ... --pomin ... --json` na zdalnym komputerze."""
    argumenty = [
        "automat",
        automat_id,
        "--limit",
        str(limit),
        "--pomin",
        str(pomin),
        "--json",
    ]
    return _wywolaj_json(polecenia, komputer.adres_ssh, argumenty, limit_s=limit_s)


def wykonaj_akcje_zdalna(
    polecenia: Polecenia,
    komputer: Komputer,
    automat_id: str,
    czynnosc: str,
    *,
    grupa: str | None = None,
    limit_s: float = LIMIT_ODCZYTU_S,
) -> dict[str, Any]:
    """Woła `pulsator akcja <id> <czynnosc> ... --json` na zdalnym komputerze."""
    argumenty = ["akcja", automat_id, czynnosc]
    if grupa is not None:
        argumenty.extend(["--grupa", grupa])
    argumenty.append("--json")
    return _wywolaj_json(polecenia, komputer.adres_ssh, argumenty, limit_s=limit_s)


def sledz_wszystkie_zdalne(
    polecenia: Polecenia,
    komputer: Komputer,
    identyfikatory: list[str] | None,
    limit_s: float = LIMIT_ODCZYTU_S,
) -> dict[str, Any]:
    """Woła `pulsator akcja-wszystkie sledz --json`: bez listy id podgląd, z listą zmiana."""
    argumenty = ["akcja-wszystkie", "sledz", "--json"]
    if identyfikatory is None:
        return _wywolaj_json(polecenia, komputer.adres_ssh, [*argumenty, "--podglad"], limit_s)
    wejscie = json.dumps({"id": identyfikatory}, ensure_ascii=False)
    return _wywolaj_json(polecenia, komputer.adres_ssh, argumenty, limit_s, wejscie)


def pobierz_skille_zdalne(
    polecenia: Polecenia,
    komputer: Komputer,
    limit_s: float = LIMIT_ODCZYTU_S,
) -> dict[str, Any]:
    """Woła `pulsator skille --json` na zdalnym komputerze przez SSH."""
    return _wywolaj_json(polecenia, komputer.adres_ssh, ["skille", "--json"], limit_s=limit_s)


def utworz_automat_zdalny(
    polecenia: Polecenia,
    komputer: Komputer,
    dane: Any,
    limit_s: float = LIMIT_ODCZYTU_S,
) -> dict[str, Any]:
    """Woła `pulsator nowy --json` na zdalnym komputerze, podając dane JSON przez stdin."""
    return _wywolaj_json(
        polecenia,
        komputer.adres_ssh,
        ["nowy", "--json"],
        limit_s=limit_s,
        wejscie=json.dumps(dane, ensure_ascii=False),
    )


async def odswiez_komputer(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    komputer: Komputer,
    limit_s: float = LIMIT_ODCZYTU_S,
) -> bool:
    """Pobiera `pulsator stan --json` jednego komputera i zapisuje migawkę albo błąd.

    Stan, z którego wynika, że tamten zbieracz nie pracuje, daje migawkę i błąd z powodem.
    """
    try:
        dane = await asyncio.to_thread(
            _wywolaj_json, polecenia, komputer.adres_ssh, ["stan", "--json"], limit_s
        )
    except BladOperacji as blad:
        zapisz_blad(baza, komputer.nazwa, blad.komunikat)
        return False
    except Exception as blad:
        log.exception("odczyt zdalnego komputera %s zawiódł", komputer.nazwa)
        zapisz_blad(baza, komputer.nazwa, str(blad) or napisy()["zdalny_zly_json"])
        return False

    system = dane.get("system") if isinstance(dane.get("system"), str) else None
    surowa_wersja = dane.get("wersja")
    wersja_dane: dict[str, Any] = surowa_wersja if isinstance(surowa_wersja, dict) else {}
    numer = wersja_dane.get("numer") if isinstance(wersja_dane.get("numer"), str) else None
    commit = wersja_dane.get("commit") if isinstance(wersja_dane.get("commit"), str) else None
    migawka = json.dumps(dane, ensure_ascii=False)
    zapisz_odczyt(
        baza,
        komputer.nazwa,
        migawka,
        zegar.teraz().isoformat(),
        system=system,
        wersja=numer,
        commit=commit,
    )
    powod = powod_bez_danych(dane, zegar.teraz())
    if powod is not None:
        zapisz_blad(baza, komputer.nazwa, powod)
        return False
    return True


async def obieg_zdalnych(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    limit_s: float = LIMIT_ODCZYTU_S,
) -> dict[str, bool]:
    """Jeden obieg: odpytuje wszystkie zdalne komputery równolegle z limitem czasu."""
    komputery = lista_komputerow(baza)
    if not komputery:
        return {}
    wyniki = await asyncio.gather(
        *(odswiez_komputer(baza, polecenia, zegar, k, limit_s=limit_s) for k in komputery)
    )
    return dict(zip((k.nazwa for k in komputery), wyniki, strict=True))


async def petla_zdalnych(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    odstep_s: float = ODSTEP_ZDALNYCH_S,
    limit_s: float = LIMIT_ODCZYTU_S,
) -> None:
    """Pętla odpytująca zdalne komputery co `odstep_s` sekund obok zbieracza."""
    while True:
        try:
            await obieg_zdalnych(baza, polecenia, zegar, limit_s=limit_s)
        except Exception:
            log.exception("obieg odpytywania zdalnych komputerów zawiódł")
        await asyncio.sleep(odstep_s)
