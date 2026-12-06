"""Tworzenie nowego automatu ze skilla: walidacja, zapis w bazie i w harmonogramie (S25, S28)."""

import platform
import uuid
from typing import Any

from pulsator.baza import Baza
from pulsator.grupy import dobierz_grupe
from pulsator.harmonogram import Harmonogram
from pulsator.model import Automat
from pulsator.pora import BladPory, rozbierz_pore

POZIOMY_ZGODY = ("auto", "dontAsk", "acceptEdits", "bypassPermissions")


class BladNowegoAutomatu(ValueError):
    """Nieprawidłowe dane żądania utworzenia automatu; `klucz` wskazuje komunikat w pl.json."""

    def __init__(self, klucz: str) -> None:
        super().__init__(klucz)
        self.klucz = klucz


def _skill(dane: dict[str, Any]) -> str:
    surowy = dane.get("skill")
    if not isinstance(surowy, str):
        raise BladNowegoAutomatu("blad_brak_skilla")
    czysty = surowy.strip()
    if not czysty or "\n" in czysty or "\r" in czysty:
        raise BladNowegoAutomatu("blad_brak_skilla")
    return czysty


def _co_ma_zrobic(dane: dict[str, Any]) -> str | None:
    surowe = dane.get("co_ma_zrobic")
    if surowe is None:
        return None
    if not isinstance(surowe, str):
        raise BladNowegoAutomatu("nieprawidlowe_dane")
    czyste = surowe.strip()
    return czyste or None


def _poziom_zgody(dane: dict[str, Any]) -> str:
    surowy = dane.get("poziom_zgody")
    if surowy is None:
        return "auto"
    if not isinstance(surowy, str) or surowy not in POZIOMY_ZGODY:
        raise BladNowegoAutomatu("blad_poziomu_zgody")
    return surowy


def _nazwa(dane: dict[str, Any], domyslna: str) -> str:
    surowa = dane.get("nazwa")
    if surowa is None:
        return domyslna
    if not isinstance(surowa, str):
        raise BladNowegoAutomatu("nieprawidlowe_dane")
    return surowa.strip() or domyslna


def _grupa(dane: dict[str, Any], automat_probny: Automat) -> str:
    if "grupa" not in dane or dane["grupa"] is None:
        return dobierz_grupe(automat_probny)
    surowa = dane["grupa"]
    if not isinstance(surowa, str) or not surowa.strip():
        raise BladNowegoAutomatu("pusta_nazwa_grupy")
    return surowa.strip()


def utworz_automat_ze_skilla(baza: Baza, harmonogram: Harmonogram, dane: Any) -> dict[str, Any]:
    """Waliduje dane nowego automatu, zapisuje go w bazie i wywołuje Harmonogram.zapisz."""
    if not isinstance(dane, dict):
        raise BladNowegoAutomatu("nieprawidlowe_dane")
    skill = _skill(dane)
    co_ma_zrobic = _co_ma_zrobic(dane)
    poziom_zgody = _poziom_zgody(dane)
    nazwa = _nazwa(dane, skill)
    try:
        pora = rozbierz_pore(dane.get("pora"))
    except BladPory as blad:
        raise BladNowegoAutomatu(blad.klucz) from blad

    automat_id = f"pulsator:{uuid.uuid4().hex[:12]}"
    probny = Automat(
        id=automat_id,
        maszyna=platform.node(),
        zrodlo="pulsator",
        nazwa=nazwa,
        polecenie=f"pulsator uruchom {automat_id}",
        harmonogram_slowami=pora.slowami,
        rodzaj="porowy",
        grupa_uzytkownika=True,
        sledzony=True,
        poziom_zgody=poziom_zgody,
        skill=skill,
        co_ma_zrobic=co_ma_zrobic,
    )
    grupa = _grupa(dane, probny)
    probny.grupa = grupa

    baza.dodaj_grupe(grupa)
    baza.zapisz_automat(probny)
    harmonogram.zapisz(probny)

    return {
        "id": probny.id,
        "nazwa": probny.nazwa,
        "skill": probny.skill,
        "co_ma_zrobic": probny.co_ma_zrobic,
        "grupa": probny.grupa,
        "kiedy": probny.harmonogram_slowami,
        "wzor": pora.wzor,
        "poziom_zgody": probny.poziom_zgody,
        "zrodlo": probny.zrodlo,
        "stan": "czeka",
    }
