"""Zbieracz: co minutę przenosi automaty, przebiegi i terminy ze źródeł do bazy."""

import asyncio
import logging
import platform
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from pulsator.baza import Baza
from pulsator.grupy import przypisz_grupe
from pulsator.model import Automat
from pulsator.napisy import slownik_grup
from pulsator.zegar import Zegar
from pulsator.zrodla import ZrodloAutomatow, ZrodloOdczytu, ZrodloTerminow, ZrodloUslug
from pulsator.zrodla.cron import czy_sama_nakladka

HISTORIA = timedelta(days=30)
TERMINY_WSTECZ = timedelta(days=1)
TERMINY_NAPRZOD = timedelta(hours=12)
ODSTEP_S = 60.0
POLA_UZYTKOWNIKA = ("grupa", "grupa_uzytkownika", "schowany", "wstrzymany")
WPIS_PULSATORA = re.compile(r"uruchom\s+(pulsator:[\w.-]+)")
KLUCZ_OBIEGU = "zbieracz:obieg"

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
    return _uzupelnij_grupe(replace(nowy, **zachowane))  # type: ignore[arg-type]


def _uzupelnij_grupe(automat: Automat) -> Automat:
    """Dobiera grupę automatowi bez wyboru użytkownika: ciągłym zawsze, porowym z »Inne«.

    Automaty ciągłe z grupą dobraną automatycznie (także ze słownika) przechodzą do
    »Działają cały czas«, a porowe zapisane z »Inne« dostają grupę ze słownika; wyboru
    użytkownika (także »Inne«) nie rusza.
    """
    if automat.grupa_uzytkownika:
        return automat
    if automat.rodzaj == "ciagly":
        return przypisz_grupe(automat)
    domyslna, _ = slownik_grup()
    if automat.grupa != domyslna:
        return automat
    return przypisz_grupe(automat)


def _terminy_zrodla(zrodlo: ZrodloAutomatow, automat: Automat, teraz: datetime) -> list[datetime]:
    """Terminy z okna osi oraz najbliższy termin ze źródła bez ograniczenia oknem osi."""
    od, do = teraz - TERMINY_WSTECZ, teraz + TERMINY_NAPRZOD
    terminy = zrodlo.terminy(automat, od, do) if isinstance(zrodlo, ZrodloTerminow) else []
    if not any(t > teraz for t in terminy):
        nastepny = zrodlo.nastepny(automat)
        if nastepny is not None and nastepny >= od and nastepny not in terminy:
            return sorted([*terminy, nastepny])
    return terminy


def _automat_pulsatora(automat: Automat, pulsatora: set[str]) -> str | None:
    """ID automatu Pulsatora, którego wpis to jest (zapisał go Harmonogram), inaczej None.

    Taki wpis nie jest cudzym automatem: zostaje przy źródle `pulsator` z jego skillem
    i ustawieniami, a ze źródła biorę tylko terminy; przebiegi zapisuje nakładka.
    """
    if automat.id in pulsatora:
        return automat.id
    trafienie = WPIS_PULSATORA.search(automat.polecenie)
    if trafienie and trafienie.group(1) in pulsatora:
        return trafienie.group(1)
    return None


def _przenies_zrodlo(
    baza: Baza, nazwa: str, zrodlo: ZrodloAutomatow, teraz: datetime, raport: Raport
) -> None:
    wszystkie = baza.automaty()
    znane = {a.id: a for a in wszystkie if a.zrodlo == nazwa}
    pulsatora = {a.id for a in wszystkie if a.zrodlo == "pulsator"}
    lista: list[Automat] = []
    for automat in zrodlo.automaty():
        wlasny = _automat_pulsatora(automat, pulsatora)
        if wlasny is None:
            lista.append(automat)
            continue
        terminy = _terminy_zrodla(zrodlo, automat, teraz)
        baza.zapisz_terminy(wlasny, terminy, teraz)
    for automat in lista:
        stary = znane.pop(automat.id, None)
        if stary is None:
            baza.zapisz_automat(przypisz_grupe(automat))
            raport.nowe += 1
        elif (scalony := _scal(automat, stary)) != stary:
            baza.zapisz_automat(scalony)
            raport.zmienione += 1
    for automat_id, stary in znane.items():
        if stary.wstrzymany:
            uzupelniony = _uzupelnij_grupe(stary)
            if uzupelniony != stary:
                baza.zapisz_automat(uzupelniony)
                raport.zmienione += 1
            continue  # zakomentowany wpis albo wyłączony timer czeka w bazie na »Wznów«
        baza.usun_automat(automat_id)
        raport.znikniete += 1
    granica = teraz - HISTORIA
    for automat in lista:
        od = max(granica, baza.ostatni_start(automat.id) or granica)
        przebiegi = [p for p in zrodlo.przebiegi(automat, od) if p.start >= granica]
        raport.przebiegi += baza.dopisz_przebiegi(przebiegi)
        terminy = _terminy_zrodla(zrodlo, automat, teraz)
        baza.zapisz_terminy(automat.id, terminy, teraz)
        if automat.rodzaj == "ciagly" and isinstance(zrodlo, ZrodloUslug):
            baza.zapisz_stan_uslugi(automat.id, zrodlo.stan_uslugi(automat))


def klucz_odczytu(zrodlo: str) -> str:
    """Klucz ustawienia z chwilą ostatniego udanego odczytu źródła (od niej liczę spóźnienia)."""
    return f"odczyt:{zrodlo}"


def ostatni_odczyt(baza: Baza, zrodlo: str) -> datetime | None:
    """Chwila ostatniego udanego obiegu źródła; None, gdy zbieracz go jeszcze nie przeczytał."""
    tekst = baza.ustawienie(klucz_odczytu(zrodlo))
    return datetime.fromisoformat(tekst) if tekst else None


def zapisz_obieg(baza: Baza, teraz: datetime) -> None:
    """Wiersz tej maszyny i chwila skończonego obiegu: znak, że zbieracz naprawdę pracuje."""
    with baza.polaczenie:
        baza.polaczenie.execute(
            "INSERT OR REPLACE INTO maszyna (nazwa, system) VALUES (?, ?)",
            (platform.node(), platform.system()),
        )
        baza.polaczenie.execute(
            "REPLACE INTO ustawienia VALUES (?, ?)", (KLUCZ_OBIEGU, teraz.isoformat())
        )


def ostatni_obieg(baza: Baza) -> datetime | None:
    """Chwila ostatniego skończonego obiegu zbieracza; None, gdy nie było żadnego."""
    tekst = baza.ustawienie(KLUCZ_OBIEGU)
    jest = baza.polaczenie.execute("SELECT 1 FROM maszyna LIMIT 1").fetchone()
    return datetime.fromisoformat(tekst) if tekst and jest else None


def zbierz(baza: Baza, zrodla: Zrodla, teraz: datetime) -> Raport:
    """Jeden obieg: każde dostępne źródło do bazy, potem czyszczenie historii starszej niż 30 dni.

    Po udanym przeniesieniu źródła zapisuję chwilę jego odczytu (źródło z dziennikiem podaje ją
    samo, inne dostają `teraz`): dane w bazie są aktualne na tę chwilę, więc panel liczy od niej
    spóźnienia (S18), a nie od bieżącej chwili.

    Klucz słownika `zrodla` to wartość pola `zrodlo` automatów, które źródło podaje; po nim
    zbieracz poznaje automaty, które ze źródła zniknęły.
    """
    raport = Raport()
    for nazwa, zrodlo in zrodla.items():
        try:
            if zrodlo.dostepne():
                _przenies_zrodlo(baza, nazwa, zrodlo, teraz, raport)
                odczyt = zrodlo.chwila_odczytu() if isinstance(zrodlo, ZrodloOdczytu) else teraz
                if odczyt is not None:
                    baza.ustaw(klucz_odczytu(nazwa), odczyt.isoformat())
        except Exception:
            log.exception("źródło %s zawiodło w tym obiegu", nazwa)
    raport.usuniete_przebiegi = baza.usun_starsze(teraz - HISTORIA)
    zapisz_obieg(baza, teraz)
    return raport


async def petla_zbieracza(
    baza: Baza,
    zrodla: Callable[[], Zrodla],
    zegar: Zegar,
    odstep_s: float = ODSTEP_S,
    przed_obiegiem: Callable[[], object] | None = None,
) -> None:
    """Obieg co `odstep_s` sekund; `zrodla()` co obieg decyduje, które źródło powstaje od nowa.

    `przed_obiegiem` (np. naprawa ścieżek w crontabie) rusza na początku każdego obiegu.
    """
    while True:
        try:
            if przed_obiegiem is not None:
                await asyncio.to_thread(przed_obiegiem)
        except Exception:
            log.exception("czynność przed obiegiem zbieracza zawiodła")
        try:
            await asyncio.to_thread(zbierz, baza, zrodla(), zegar.teraz())
        except Exception:
            log.exception("obieg zbieracza zawiódł")
        await asyncio.sleep(odstep_s)
