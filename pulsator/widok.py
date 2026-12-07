"""Stan panelu w kształcie stałej D z docs/szkic-panelu.html, liczony z bazy na daną chwilę."""

import platform
from datetime import datetime, timedelta
from typing import Any

from pulsator import strefa
from pulsator.baza import Baza
from pulsator.grupy import uporzadkuj_grupy
from pulsator.model import Automat, Przebieg, Stan, StanUslugi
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


def _chwila_danych(baza: Baza, a: Automat, teraz: datetime) -> datetime:
    """Chwila, na którą baza zna starty automatu: ostatni odczyt jego źródła (S18).

    Między obiegami zbieracza starty są w dzienniku, ale jeszcze nie w bazie; spóźnienie liczone
    od bieżącej chwili pokazywałoby wtedy jako spóźnione automaty, które ruszyły. Automaty bez
    odczytu źródła (np. własne Pulsatora, których przebiegi zapisuje nakładka) liczę od teraz.
    """
    odczyt = ostatni_odczyt(baza, a.zrodlo)
    return min(odczyt, teraz) if odczyt else teraz


def _automat(baza: Baza, a: Automat, teraz: datetime) -> dict[str, Any]:
    wszystkie = baza.przebiegi(a.id, teraz - HISTORIA)
    tydzien = [p for p in wszystkie if p.start >= teraz - TYDZIEN]
    czasy = [p.czas_s for p in tydzien if p.czas_s is not None and p.wynik != "pominiety"]
    ostatni = wszystkie[-1] if wszystkie else None
    terminy = baza.terminy(a.id, teraz - HISTORIA, teraz + NAPRZOD * timedelta(minutes=KUBEL_MIN))
    nastepne = [] if a.wstrzymany else [t for t in terminy if t >= teraz]
    nastepny = (
        None
        if a.wstrzymany or a.rodzaj == "ciagly"
        else (nastepne[0] if nastepne else baza.nastepny_termin(a.id, teraz))
    )
    usluga = baza.stan_uslugi(a.id) if a.rodzaj == "ciagly" else None
    if a.rodzaj == "ciagly":
        stan = stan_ciagly(usluga)
    else:
        minione = [t for t in terminy if t < teraz]
        stan = stan_porowy(wszystkie, minione, _chwila_danych(baza, a, teraz), a.wstrzymany)
    return {
        "id": a.id,
        "nazwa": a.nazwa,
        "grupa": a.grupa,
        "kiedy": a.harmonogram_slowami,
        "skill": a.skill or False,
        "zrodlo": a.zrodlo,
        "stan": stan,
        "kafel": KAFEL.get(stan, stan),
        "ostatni": {"t": ostatni.start.isoformat(), "wynik": ostatni.wynik} if ostatni else None,
        "nastepny": nastepny.isoformat() if nastepny else None,
        "ok7": sum(p.wynik == "udany" for p in tydzien),
        "bledy7": sum(p.wynik in BLEDY for p in tydzien),
        "razem7": len(tydzien),
        "sredni_s": sum(czasy) / len(czasy) if czasy else None,
        "seria": [{"t": p.start.isoformat(), "w": p.wynik, "s": p.czas_s} for p in wszystkie][
            -SERIA:
        ],
        "os": os_doby(wszystkie, teraz),
        "przyszle": przyszle(nastepne, teraz),
        "bledy_lista": [p.start.isoformat() for p in tydzien if p.wynik in BLEDY],
        "usluga": _usluga(usluga),
        "techniczne": a.polecenie,
        "opis_systemu": None,
        "wzor": None,
        "poziom_zgody": a.poziom_zgody,
        "rodzaj": a.rodzaj,
        "wstrzymany": a.wstrzymany,
    }


def _schowany(a: Automat) -> dict[str, Any]:
    return {
        "id": a.id,
        "nazwa": a.nazwa,
        "grupa": a.grupa,
        "zrodlo": a.zrodlo,
        "kiedy": a.harmonogram_slowami,
    }


def stan_panelu(baza: Baza, teraz: datetime) -> dict[str, Any]:
    wszystkie = baza.automaty()
    widoczne = [a for a in wszystkie if not a.schowany]
    schowane = [_schowany(a) for a in wszystkie if a.schowany]
    grupy = uporzadkuj_grupy([*(a.grupa for a in widoczne), *baza.grupy()])
    return {
        "teraz": teraz.isoformat(),
        "strefa": strefa.strefa_komputera(teraz),
        "maszyna": platform.node(),
        "system": platform.system(),
        "automaty": [_automat(baza, a, teraz) for a in widoczne],
        "schowane": schowane,
        "grupy": grupy,
        "skille": [],
        "kubel_min": KUBEL_MIN,
        "wstecz": WSTECZ,
        "naprzod": NAPRZOD,
    }
