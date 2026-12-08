"""Crontab sprzed Pulsatora: oryginały zamiast nakładek, bez wierszy automatów Pulsatora."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from pulsator.harmonogram.cron import PREFIKS_WSTRZYMANIA, wiersz_automatu
from pulsator.harmonogram.pora import PREFIKS_ID_PULSATORA, BladHarmonogramu
from pulsator.sterowanie.cron import DOPISEK
from pulsator.zrodla.cron import rozbierz_wiersz_crona

ZNACZNIK_PULSATORA = re.compile(r" # pulsator:(\S+)$")


@dataclass
class Przywrocenie:
    """Nowa treść crontaba i id automatów, których wiersze zmieniono albo usunięto."""

    tresc: str
    przywrocone: list[str] = field(default_factory=list)
    usuniete: list[str] = field(default_factory=list)
    bez_oryginalu: list[str] = field(default_factory=list)


def automat_pulsatora(wiersz: str) -> str | None:
    """Id automatu Pulsatora (ze skilla), którego wpis harmonogramu to ten wiersz; inaczej None."""
    czysty = wiersz.strip().removeprefix(PREFIKS_WSTRZYMANIA.strip()).strip()
    znalezione = ZNACZNIK_PULSATORA.search(czysty)
    if znalezione is None:
        return None
    automat_id = PREFIKS_ID_PULSATORA + znalezione.group(1)
    try:
        return automat_id if wiersz_automatu(wiersz, automat_id) else None
    except BladHarmonogramu:
        return None


def _oryginal(oryginaly: Mapping[str, str], automat_id: str, reszta: str, wiersz: str) -> str:
    """Oryginał z bazy, a bez niego polecenie zapisane w nakładce po `--`; pusty, gdy brak obu."""
    return oryginaly.get(automat_id) or (wiersz if reszta else "")


def przywroc_crontab(crontab: str, oryginaly: Mapping[str, str]) -> Przywrocenie:
    """Każdy wiersz z nakładką wraca do oryginału, wiersze automatów Pulsatora znikają.

    Wstrzymany przez panel (`#<wiersz> # pulsator-wstrzymany`) wraca jako zakomentowany
    oryginał z tym samym dopiskiem. Drugi wiersz z nakładką tego samego automatu to dubel
    i znika. Pozostałe wiersze zostają bajt w bajt.
    """
    wynik = Przywrocenie("")
    nowe: list[str] = []
    for z_koncem in crontab.splitlines(keepends=True):
        surowy = z_koncem.rstrip("\r\n")
        koniec = z_koncem[len(surowy) :]
        wlasny = automat_pulsatora(surowy)
        if wlasny is not None:
            if wlasny not in wynik.usuniete:
                wynik.usuniete.append(wlasny)
            continue
        wstrzymany = surowy.startswith("#") and surowy.endswith(DOPISEK)
        rozbity = rozbierz_wiersz_crona(surowy[1 : -len(DOPISEK)] if wstrzymany else surowy)
        if rozbity is None or not rozbity.nakladka:
            nowe.append(z_koncem)
            continue
        if rozbity.id in wynik.przywrocone:
            continue
        z_reszty = f"{rozbity.prefiks}{rozbity.reszta_po_nakladce}{rozbity.komentarz_sufiks}"
        oryginal = _oryginal(oryginaly, rozbity.id, rozbity.reszta_po_nakladce, z_reszty)
        if not oryginal:
            if rozbity.id not in wynik.bez_oryginalu:
                wynik.bez_oryginalu.append(rozbity.id)
            nowe.append(z_koncem)
            continue
        nowe.append((f"#{oryginal}{DOPISEK}" if wstrzymany else oryginal) + koniec)
        wynik.przywrocone.append(rozbity.id)
    wynik.tresc = "".join(nowe)
    return wynik
