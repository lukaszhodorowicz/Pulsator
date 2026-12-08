"""Stan panelu (dane, które panel wyświetla), liczony z bazy na daną chwilę."""

import platform
from datetime import datetime, timedelta
from typing import Any

from pulsator import strefa
from pulsator.baza import Baza
from pulsator.grupy import uporzadkuj_grupy
from pulsator.model import Automat, Przebieg, Stan, StanUslugi
from pulsator.pora import kiedy_do_panelu
from pulsator.zapytania import (
    bledy_tygodnia,
    kubelki_osi_doby,
    kubelki_przyszle,
    liczby_tygodnia,
    nastepne_terminy,
    ostatni_niepominiety_wynik,
    ostatnia_pora_przed,
    ostatnie_seria,
    stany_uslug,
)
from pulsator.zbieracz import HISTORIA, ostatni_odczyt

KUBEL_MIN = 15
WSTECZ = 96
NAPRZOD = 48
SERIA = 30
SPOZNIENIE = timedelta(minutes=2)
TYDZIEN = timedelta(days=7)
BLEDY = ("blad", "zablokowany")
STAN_Z_WYNIKU: dict[str, Stan] = {
    "udany": "dziala",
    "blad": "padlo",
    "zablokowany": "padlo",
    "ruszyl": "bez_wyniku",
}
KAFEL: dict[str, Stan] = {"chodzi": "dziala", "stoi": "padlo"}


def spozniony(przebiegi: list[Przebieg], minione: list[datetime], teraz: datetime) -> bool:
    """Ostatnia pora z harmonogramu minęła ponad 2 minuty temu, a od niej nie było startu (S18)."""
    pory = [t for t in minione if t < teraz - SPOZNIENIE]
    if not pory:
        return False
    return not any(p.start >= pory[-1] for p in przebiegi)


def stan_porowy(
    przebiegi: list[Przebieg], minione: list[datetime], teraz: datetime, wstrzymany: bool = False
) -> Stan:
    """Brak przebiegów = czeka; potem spóźnienie; inaczej stan z ostatniego niepominiętego."""
    if not przebiegi:
        return "czeka"
    if not wstrzymany and spozniony(przebiegi, minione, teraz):
        return "spozniony"
    niepominiete = [p for p in przebiegi if p.wynik != "pominiety"]
    if not niepominiete:
        return "czeka"
    return STAN_Z_WYNIKU[niepominiete[-1].wynik]


def stan_ciagly(usluga: StanUslugi | None) -> Stan:
    return usluga.stan if usluga else "czeka"


def os_doby(przebiegi: list[Przebieg], teraz: datetime) -> list[list[int]]:
    """96 kubełków po 15 min wstecz od teraz: [udane, błędy, ruszył, pominięte]."""
    kubel = timedelta(minutes=KUBEL_MIN)
    poczatek = teraz - WSTECZ * kubel
    os = [[0, 0, 0, 0] for _ in range(WSTECZ)]
    for p in przebiegi:
        if not poczatek <= p.start < teraz:
            continue
        i = int((p.start - poczatek) / kubel)
        if p.wynik == "udany":
            j = 0
        elif p.wynik in BLEDY:
            j = 1
        elif p.wynik == "pominiety":
            j = 3
        else:
            j = 2
        os[i][j] += 1
    return os


def przyszle(terminy: list[datetime], teraz: datetime) -> list[int]:
    """48 kubełków po 15 min naprzód od teraz z liczbą zaplanowanych przebiegów."""
    kubel = timedelta(minutes=KUBEL_MIN)
    wynik = [0] * NAPRZOD
    for t in terminy:
        if teraz <= t < teraz + NAPRZOD * kubel:
            wynik[int((t - teraz) / kubel)] += 1
    return wynik


def _usluga(u: StanUslugi | None) -> dict[str, Any] | None:
    if u is None:
        return None
    return {"od": u.od.isoformat() if u.od else None, "restarty": u.restarty}


def chwila_danych(
    baza: Baza, zrodlo: str, teraz: datetime, odczyty: dict[str, datetime] | None = None
) -> datetime:
    """Chwila, na którą baza zna starty źródła: ostatni odczyt dziennika (S18) albo `teraz`."""
    if odczyty is not None and zrodlo in odczyty:
        return odczyty[zrodlo]
    odczyt = ostatni_odczyt(baza, zrodlo)
    wynik = min(odczyt, teraz) if odczyt else teraz
    if odczyty is not None:
        odczyty[zrodlo] = wynik
    return wynik


def stan_automatu_porowego(
    baza: Baza,
    a: Automat,
    teraz: datetime,
    chwila: datetime,
    ostatni: tuple[str, str] | None,
    seria: list[dict[str, Any]] | None = None,
) -> Stan:
    """Stan automatu porowego liczony punktowo w SQL bez wczytywania całej historii."""
    if ostatni is None:
        return "czeka"
    start_iso, wynik = ostatni
    granica = teraz - HISTORIA
    if not a.wstrzymany:
        pora = ostatnia_pora_przed(baza, a.id, granica, chwila - SPOZNIENIE)
        if pora is not None and datetime.fromisoformat(start_iso) < datetime.fromisoformat(pora):
            return "spozniony"
    if wynik != "pominiety":
        return STAN_Z_WYNIKU[wynik]
    if seria:
        for p in reversed(seria):
            if p["w"] != "pominiety":
                return STAN_Z_WYNIKU[str(p["w"])]
    niepom = ostatni_niepominiety_wynik(baza, a.id, granica)
    return STAN_Z_WYNIKU[niepom] if niepom else "czeka"


def _schowany(a: Automat) -> dict[str, Any]:
    return {
        "id": a.id,
        "nazwa": a.nazwa,
        "grupa": a.grupa,
        "zrodlo": a.zrodlo,
        "kiedy": kiedy_do_panelu(a),
    }


def stan_panelu(baza: Baza, teraz: datetime) -> dict[str, Any]:
    wszystkie = baza.automaty()
    widoczne = [a for a in wszystkie if not a.schowany]
    schowane = [_schowany(a) for a in wszystkie if a.schowany]
    grupy = uporzadkuj_grupy([*(a.grupa for a in widoczne), *baza.grupy()])
    granica = teraz - HISTORIA
    od_tygodnia = teraz - TYDZIEN
    identyfikatory = [a.id for a in widoczne]
    liczby7 = liczby_tygodnia(baza, od_tygodnia, identyfikatory)
    bledy7 = bledy_tygodnia(baza, od_tygodnia, identyfikatory)
    osie = kubelki_osi_doby(baza, teraz, WSTECZ, KUBEL_MIN, identyfikatory)
    przyszle_mapa = kubelki_przyszle(baza, teraz, NAPRZOD, KUBEL_MIN, identyfikatory)
    nastepne = nastepne_terminy(baza, teraz, identyfikatory)
    uslugi = stany_uslug(baza)
    odczyty: dict[str, datetime] = {}

    wiersze: list[dict[str, Any]] = []
    for a in widoczne:
        seria = ostatnie_seria(baza, a.id, granica, SERIA)
        ostatni = (str(seria[-1]["t"]), str(seria[-1]["w"])) if seria else None
        usluga = uslugi.get(a.id) if a.rodzaj == "ciagly" else None
        if a.rodzaj == "ciagly":
            stan = stan_ciagly(usluga)
        else:
            stan = stan_automatu_porowego(
                baza, a, teraz, chwila_danych(baza, a.zrodlo, teraz, odczyty), ostatni, seria
            )
        razem7, ok7, bl7, sredni_s = liczby7.get(a.id, (0, 0, 0, None))
        nastepny = None if a.wstrzymany or a.rodzaj == "ciagly" else nastepne.get(a.id)
        przyszle_a = [0] * NAPRZOD if a.wstrzymany else przyszle_mapa.get(a.id, [0] * NAPRZOD)
        os_a = osie.get(a.id) or [[0, 0, 0, 0] for _ in range(WSTECZ)]
        wiersze.append(
            {
                "id": a.id,
                "nazwa": a.nazwa,
                "grupa": a.grupa,
                "kiedy": kiedy_do_panelu(a),
                "skill": a.skill or False,
                "zrodlo": a.zrodlo,
                "stan": stan,
                "kafel": KAFEL.get(stan, stan),
                "ostatni": {"t": ostatni[0], "wynik": ostatni[1]} if ostatni else None,
                "nastepny": nastepny,
                "ok7": ok7,
                "bledy7": bl7,
                "razem7": razem7,
                "sredni_s": sredni_s,
                "seria": seria,
                "os": os_a,
                "przyszle": przyszle_a,
                "bledy_lista": bledy7.get(a.id, []),
                "usluga": _usluga(usluga),
                "techniczne": a.polecenie,
                "opis_systemu": None,
                "wzor": None,
                "poziom_zgody": a.poziom_zgody,
                "rodzaj": a.rodzaj,
                "wstrzymany": a.wstrzymany,
                "sledzony": a.sledzony,
            }
        )
    return {
        "teraz": teraz.isoformat(),
        "strefa": strefa.strefa_komputera(teraz),
        "maszyna": platform.node(),
        "system": platform.system(),
        "automaty": wiersze,
        "schowane": schowane,
        "grupy": grupy,
        "skille": [],
        "kubel_min": KUBEL_MIN,
        "wstecz": WSTECZ,
        "naprzod": NAPRZOD,
    }
