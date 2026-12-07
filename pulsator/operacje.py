"""Wspólne operacje panelu i CLI: stan, szczegóły automatu oraz akcje na pojedynczym automacie."""

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from pulsator.baza import Baza
from pulsator.harmonogram import BladHarmonogramu, Harmonogram
from pulsator.napisy import napisy
from pulsator.nowy_automat import BladNowegoAutomatu, utworz_automat_ze_skilla
from pulsator.skille import wykryj_skille
from pulsator.sledzenie import BladSledzenia, wlacz_sledzenie, wylacz_sledzenie
from pulsator.sledzenie_zbiorcze import podglad_sledzenia, sledz_wszystkie
from pulsator.sterowanie import BladSterowania, Sterownik
from pulsator.system import Polecenia
from pulsator.szczegoly import ILE_PRZEBIEGOW, MAKS_LIMIT, szczegoly_automatu
from pulsator.wersja import Wersja
from pulsator.widok import stan_panelu
from pulsator.zegar import Zegar

AKCJE_STEROWANIA = ("uruchom", "wstrzymaj", "wznow", "usun")


class BladOperacji(Exception):
    """Kontrolowany błąd operacji; komunikat trafia zarówno do odpowiedzi HTTP, jak i JSON w CLI."""

    def __init__(self, komunikat: str, kod_http: int = 400) -> None:
        super().__init__(komunikat)
        self.komunikat = komunikat
        self.kod_http = kod_http

    @classmethod
    def z_klucza(cls, klucz: str, kod_http: int = 400) -> "BladOperacji":
        return cls(napisy()[klucz], kod_http)


def pobierz_stan(
    baza: Baza,
    teraz: datetime,
    wersja: Wersja,
    start_panelu: datetime | None = None,
) -> dict[str, Any]:
    """Stan panelu wzbogacony o wersję Pulsatora (wspólny dla GET /api/stan i `stan --json`)."""
    dane = stan_panelu(baza, teraz)
    return {**dane, "wersja": wersja.do_slownika(start_panelu)}


def pobierz_szczegoly(
    baza: Baza,
    automat_id: str,
    teraz: datetime,
    limit: int = ILE_PRZEBIEGOW,
    pomin: int = 0,
) -> dict[str, Any]:
    """Szczegóły pojedynczego automatu (wspólne dla GET /api/automat/{id} i `automat --json`)."""
    ograniczony_limit = max(1, min(MAKS_LIMIT, limit))
    ograniczone_pomin = max(0, pomin)
    dane = szczegoly_automatu(baza, automat_id, teraz, ograniczony_limit, ograniczone_pomin)
    if dane is None:
        raise BladOperacji.z_klucza("automat_nieznany", 404)
    return dane


def zmien_grupe(baza: Baza, automat_id: str, grupa: object) -> dict[str, Any]:
    """Przypisuje automat do wskazanej grupy użytkownika."""
    if not isinstance(grupa, str) or not grupa.strip():
        raise BladOperacji.z_klucza("pusta_nazwa_grupy", 400)
    zmieniony = baza.ustaw_grupe(automat_id, grupa.strip())
    if zmieniony is None:
        raise BladOperacji.z_klucza("nie_znaleziono_automatu", 404)
    return {"id": zmieniony.id, "grupa": zmieniony.grupa}


def ustaw_widocznosc(baza: Baza, automat_id: str, schowany: bool) -> dict[str, Any]:
    """Chowa albo odkrywa automat w bazie."""
    zmieniony = baza.ustaw_schowany(automat_id, schowany)
    if zmieniony is None:
        raise BladOperacji.z_klucza("nie_znaleziono_automatu", 404)
    return {"id": zmieniony.id, "schowany": zmieniony.schowany}


def steruj(
    baza: Baza,
    sterowniki: Mapping[str, Sterownik],
    automat_id: str,
    akcja: str,
) -> dict[str, Any]:
    """Wykonuje akcję sterownika źródła: uruchom, wstrzymaj, wznow albo usun (S30, S31)."""
    if akcja not in AKCJE_STEROWANIA:
        raise BladOperacji.z_klucza("nieznana_akcja", 400)
    a = baza.automat(automat_id)
    if a is None:
        raise BladOperacji.z_klucza("nie_znaleziono_automatu", 404)
    if akcja == "usun" and not a.wstrzymany:
        raise BladOperacji.z_klucza("usun_najpierw_wstrzymaj", 409)
    sterownik = sterowniki.get(a.zrodlo)
    if sterownik is None:
        raise BladOperacji.z_klucza("nie_zaimplementowane", 501)
    try:
        getattr(sterownik, akcja)(a)
    except BladSterowania as blad:
        raise BladOperacji(str(blad), blad.kod_http) from blad
    if akcja == "uruchom":
        return {"id": a.id, "uruchomiony": True}
    if akcja == "usun":
        baza.usun_automat(a.id)
        return {"id": a.id, "usuniety": True}
    zmieniony = baza.ustaw_wstrzymany(a.id, akcja == "wstrzymaj")
    return {"id": a.id, "wstrzymany": bool(zmieniony and zmieniony.wstrzymany)}


def zmien_sledzenie(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    automat_id: str,
    program: str,
    wylacz: bool = False,
) -> dict[str, Any]:
    """Włącza albo wyłącza śledzenie wyniku dla automatu z crona (S16)."""
    try:
        wynik = (
            wylacz_sledzenie(baza, polecenia, zegar, automat_id)
            if wylacz
            else wlacz_sledzenie(baza, polecenia, zegar, automat_id, program)
        )
    except BladSledzenia as blad:
        raise BladOperacji.z_klucza(blad.klucz, blad.kod_http) from blad
    return {
        "id": wynik.id,
        "sledzony": wynik.sledzony,
        "kopia": str(wynik.kopia) if wynik.kopia else None,
    }


def podglad_sledzenia_wszystkich(baza: Baza, polecenia: Polecenia) -> dict[str, Any]:
    """Lista do okna »Śledź wszystkie nieśledzone«; tylko czyta crontab (S45)."""
    try:
        return podglad_sledzenia(baza, polecenia).do_slownika()
    except BladSledzenia as blad:
        raise BladOperacji.z_klucza(blad.klucz, blad.kod_http) from blad


def lista_id(dane: object) -> list[str]:
    """Niepusta lista id z obiektu `{"id": [...]}`; inaczej błąd nieprawidłowych danych."""
    lista = dane.get("id") if isinstance(dane, dict) else None
    if not isinstance(lista, list) or not lista or not all(isinstance(x, str) for x in lista):
        raise BladOperacji.z_klucza("nieprawidlowe_dane", 400)
    return [str(x) for x in lista]


def sledz_wszystkie_automaty(
    baza: Baza, polecenia: Polecenia, zegar: Zegar, program: str, identyfikatory: list[str]
) -> dict[str, Any]:
    """Włącza śledzenie wskazanych automatów crona jednym zapisem crontaba (S45)."""
    try:
        return sledz_wszystkie(baza, polecenia, zegar, identyfikatory, program).do_slownika()
    except BladSledzenia as blad:
        raise BladOperacji.z_klucza(blad.klucz, blad.kod_http) from blad


def wykonaj_akcje(
    baza: Baza,
    sterowniki: Mapping[str, Sterownik],
    polecenia: Polecenia,
    zegar: Zegar,
    program: str,
    automat_id: str,
    akcja: str,
    grupa: str | None = None,
) -> dict[str, Any]:
    """Wspólny punkt wywołania wszystkich akcji automatu po nazwie czynności."""
    if akcja in AKCJE_STEROWANIA:
        return steruj(baza, sterowniki, automat_id, akcja)
    if akcja == "sledz":
        return zmien_sledzenie(baza, polecenia, zegar, automat_id, program, wylacz=False)
    if akcja in ("wylacz-sledzenie", "wylacz_sledzenie", "niesledz"):
        return zmien_sledzenie(baza, polecenia, zegar, automat_id, program, wylacz=True)
    if akcja == "schowaj":
        return ustaw_widocznosc(baza, automat_id, True)
    if akcja == "odkryj":
        return ustaw_widocznosc(baza, automat_id, False)
    if akcja == "grupa":
        return zmien_grupe(baza, automat_id, grupa)
    raise BladOperacji.z_klucza("nieznana_akcja", 400)


def pobierz_skille(katalog_claude: Path | None = None) -> dict[str, Any]:
    """Lista skilli tego komputera (wspólna dla GET /api/skille i `skille --json`)."""
    return {"skille": [s.do_slownika() for s in wykryj_skille(katalog_claude)]}


def utworz_automat(
    baza: Baza,
    harmonogram: Harmonogram,
    dane: Any,
    teraz: datetime,
) -> dict[str, Any]:
    """Tworzy automat ze skilla (wspólne dla POST /api/automaty i `nowy --json`)."""
    try:
        return utworz_automat_ze_skilla(baza, harmonogram, dane, teraz)
    except BladNowegoAutomatu as blad:
        raise BladOperacji.z_klucza(blad.klucz, 400) from blad
    except BladHarmonogramu as blad:
        raise BladOperacji(str(blad), 500) from blad
