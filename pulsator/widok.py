"""Stan panelu w kształcie stałej D z docs/szkic-panelu.html, liczony z bazy na daną chwilę."""

import platform
from datetime import datetime, timedelta
from typing import Any

from pulsator.baza import Baza
from pulsator.grupy import uporzadkuj_grupy
from pulsator.model import Automat, Przebieg

KUBEL_MIN = 15
WSTECZ = 96
NAPRZOD = 48


def _stan(przebiegi: list[Przebieg]) -> str:
    """Wstępna reguła stanu; pełne reguły (spóźnienie, chodzi, stoi) dojdą w kolejnych zadaniach."""
    if not przebiegi:
        return "czeka"
    return {"udany": "dziala", "blad": "padlo", "zablokowany": "padlo"}.get(
        przebiegi[-1].wynik, "bez_wyniku"
    )


def _automat(baza: Baza, a: Automat, teraz: datetime) -> dict[str, Any]:
    tydzien = baza.przebiegi(a.id, teraz - timedelta(days=7))
    seria = [p for p in tydzien if p.start >= teraz - timedelta(minutes=KUBEL_MIN * WSTECZ)]
    czasy = [p.czas_s for p in tydzien if p.czas_s is not None]
    ostatni = tydzien[-1] if tydzien else None
    return {
        "id": a.id,
        "nazwa": a.nazwa,
        "grupa": a.grupa,
        "kiedy": a.harmonogram_slowami,
        "skill": a.skill or False,
        "zrodlo": a.zrodlo,
        "stan": _stan(tydzien),
        "ostatni": {"t": ostatni.start.isoformat(), "wynik": ostatni.wynik} if ostatni else None,
        "nastepny": None,
        "ok7": sum(p.wynik == "udany" for p in tydzien),
        "bledy7": sum(p.wynik in ("blad", "zablokowany") for p in tydzien),
        "razem7": len(tydzien),
        "sredni_s": sum(czasy) / len(czasy) if czasy else None,
        "seria": [{"t": p.start.isoformat(), "w": p.wynik, "s": p.czas_s} for p in seria],
        "os": [],
        "przyszle": [],
        "bledy_lista": [
            {"t": p.start.isoformat(), "powod": p.powod}
            for p in tydzien
            if p.wynik in ("blad", "zablokowany")
        ],
        "techniczne": a.polecenie,
        "opis_systemu": None,
        "wzor": None,
        "poziom_zgody": a.poziom_zgody,
        "rodzaj": a.rodzaj,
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
