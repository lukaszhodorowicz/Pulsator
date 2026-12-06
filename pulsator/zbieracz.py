"""Zbieracz: co minutę przenosi automaty, przebiegi i terminy ze źródeł do bazy."""

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.zegar import Zegar
from pulsator.zrodla import ZrodloAutomatow, ZrodloTerminow, ZrodloUslug
from pulsator.zrodla.cron import czy_sama_nakladka

HISTORIA = timedelta(days=30)
TERMINY_WSTECZ = timedelta(days=1)
TERMINY_NAPRZOD = timedelta(hours=12)
ODSTEP_S = 60.0
POLA_UZYTKOWNIKA = ("grupa", "schowany", "wstrzymany")

Zrodla = Mapping[str, ZrodloAutomatow]
log = logging.getLogger(__name__)


@dataclass
class Raport:
    """Co zmienił jeden obieg zbieracza."""

    nowe: int = 0
    zmienione: int = 0
    znikniete: int = 0
    przebiegi: int = 0
    usuniete_przebiegi: int = 0


def _scal(nowy: Automat, stary: Automat) -> Automat:
    """Pola ze źródła biorę od nowa, a ustawienia użytkownika i oryginał nakładki zostają."""
    zachowane: dict[str, object] = {p: getattr(stary, p) for p in POLA_UZYTKOWNIKA}
    if nowy.sledzony and czy_sama_nakladka(nowy.polecenie):
        if not czy_sama_nakladka(stary.polecenie):
            zachowane["polecenie"] = stary.polecenie
        if stary.nazwa and nowy.nazwa == nowy.id:
            zachowane["nazwa"] = stary.nazwa
    return replace(nowy, **zachowane)  # type: ignore[arg-type]


def _terminy_zrodla(
    zrodlo: ZrodloAutomatow, automat: Automat, od: datetime, do: datetime
) -> list[datetime]:
    """Terminy z okna; źródło bez metody `terminy` podaje samo `nastepny`."""
    if isinstance(zrodlo, ZrodloTerminow):
        return zrodlo.terminy(automat, od, do)
    nastepny = zrodlo.nastepny(automat)
    return [nastepny] if nastepny is not None and od <= nastepny < do else []


def _przenies_zrodlo(
    baza: Baza, nazwa: str, zrodlo: ZrodloAutomatow, teraz: datetime, raport: Raport
) -> None:
    znane = {a.id: a for a in baza.automaty() if a.zrodlo == nazwa}
    lista = zrodlo.automaty()
    for automat in lista:
        stary = znane.pop(automat.id, None)
        if stary is None:
            baza.zapisz_automat(automat)
            raport.nowe += 1
        elif (scalony := _scal(automat, stary)) != stary:
            baza.zapisz_automat(scalony)
            raport.zmienione += 1
    for automat_id, stary in znane.items():
        if stary.wstrzymany:
            continue  # zakomentowany wpis albo wyłączony timer czeka w bazie na »Wznów«
        baza.usun_automat(automat_id)
        raport.znikniete += 1
    granica = teraz - HISTORIA
    for automat in lista:
        od = max(granica, baza.ostatni_start(automat.id) or granica)
        for p in zrodlo.przebiegi(automat, od):
            if p.start >= granica and baza.zapisz_przebieg(p):
                raport.przebiegi += 1
        terminy = _terminy_zrodla(zrodlo, automat, teraz - TERMINY_WSTECZ, teraz + TERMINY_NAPRZOD)
        baza.zapisz_terminy(automat.id, terminy, teraz)
        if automat.rodzaj == "ciagly" and isinstance(zrodlo, ZrodloUslug):
            baza.zapisz_stan_uslugi(automat.id, zrodlo.stan_uslugi(automat))


def zbierz(baza: Baza, zrodla: Zrodla, teraz: datetime) -> Raport:
    """Jeden obieg: każde dostępne źródło do bazy, potem czyszczenie historii starszej niż 30 dni.

    Klucz słownika `zrodla` to wartość pola `zrodlo` automatów, które źródło podaje; po nim
    zbieracz poznaje automaty, które ze źródła zniknęły.
    """
    raport = Raport()
    for nazwa, zrodlo in zrodla.items():
        try:
            if zrodlo.dostepne():
                _przenies_zrodlo(baza, nazwa, zrodlo, teraz, raport)
        except Exception:
            log.exception("źródło %s zawiodło w tym obiegu", nazwa)
    raport.usuniete_przebiegi = baza.usun_starsze(teraz - HISTORIA)
    return raport


async def petla_zbieracza(
    baza: Baza, zrodla: Callable[[], Zrodla], zegar: Zegar, odstep_s: float = ODSTEP_S
) -> None:
    """Obieg co `odstep_s` sekund; `zrodla()` co obieg decyduje, które źródło powstaje od nowa."""
    while True:
        try:
            await asyncio.to_thread(zbierz, baza, zrodla(), zegar.teraz())
        except Exception:
            log.exception("obieg zbieracza zawiódł")
        await asyncio.sleep(odstep_s)
