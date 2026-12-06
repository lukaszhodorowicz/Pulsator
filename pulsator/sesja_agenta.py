"""Polecenie sesji agenta ze skillem i ocena jej wydruku JSON (S19, S20)."""

import json
import os
from dataclasses import dataclass

from pulsator.model import Automat, Wynik
from pulsator.napisy import napisy

LINIA_UDANY = "WYNIK: udany"
LINIA_NIEUDANY = "WYNIK: nieudany"


@dataclass(frozen=True)
class Ocena:
    wynik: Wynik
    powod: str | None
    tekst: str


def prosba(automat: Automat) -> str:
    """Prośba do sesji: skill, treść pola „Co ma zrobić” i wymagana ostatnia linia wyniku."""
    czesci = [f"Użyj skilla {automat.skill}."]
    if automat.co_ma_zrobic and automat.co_ma_zrobic.strip():
        czesci.append(automat.co_ma_zrobic.strip())
    czesci.append(
        "Działasz bez człowieka, nikt nie odpowie na pytania. Na samym końcu odpowiedzi "
        f"napisz w osobnej, ostatniej linii dokładnie „{LINIA_UDANY}”, jeśli zadanie się "
        f"udało, albo „{LINIA_NIEUDANY} — <powód>”, jeśli się nie udało."
    )
    return "\n\n".join(czesci)


def polecenie_sesji(automat: Automat) -> list[str]:
    return [
        "claude",
        "-p",
        prosba(automat),
        "--permission-mode",
        automat.poziom_zgody,
        "--output-format",
        "json",
    ]


def polecenie_powloki(tekst: str, system: str | None = None) -> list[str]:
    """Polecenie automatu bez skilla przez powłokę systemu (sh, a na Windowsie cmd)."""
    if (system or os.name) == "nt":
        return ["cmd", "/c", tekst]
    return ["sh", "-c", tekst]


def _czytaj_json(wyjscie: str) -> tuple[str, list[str]]:
    """Tekst odpowiedzi i nazwy narzędzi z `permission_denials` wyniku `--output-format json`."""
    try:
        dane = json.loads(wyjscie)
    except ValueError:
        return wyjscie, []
    if not isinstance(dane, dict):
        return wyjscie, []
    tekst = dane.get("result")
    odmowy: list[str] = []
    for odmowa in dane.get("permission_denials") or []:
        nazwa = odmowa.get("tool_name") if isinstance(odmowa, dict) else None
        if isinstance(nazwa, str) and nazwa not in odmowy:
            odmowy.append(nazwa)
    return (tekst if isinstance(tekst, str) else ""), odmowy


def _linia_wyniku(tekst: str) -> str | None:
    """Ostatnia niepusta linia odpowiedzi bez ozdobników Markdown."""
    for linia in reversed(tekst.splitlines()):
        czysta = linia.strip().strip("*_`>").strip()
        if czysta:
            return czysta
    return None


def ocen_sesje(kod: int, wyjscie: str) -> Ocena:
    """Udany tylko przy kodzie 0, linii »WYNIK: udany« i braku kroków zablokowanych zgodą."""
    n = napisy()
    tekst, odmowy = _czytaj_json(wyjscie)
    if odmowy:
        return Ocena("zablokowany", n["powod_brak_zgody"].format(co=", ".join(odmowy)), tekst)
    if kod != 0:
        return Ocena("blad", n["powod_kod_wyjscia"].format(kod=kod), tekst)
    linia = _linia_wyniku(tekst) or ""
    if linia == LINIA_UDANY:
        return Ocena("udany", None, tekst)
    if linia.startswith(LINIA_NIEUDANY):
        powod = linia[len(LINIA_NIEUDANY) :].strip(" —–-:")
        return Ocena("blad", powod or n["powod_nieudany_bez_powodu"], tekst)
    return Ocena("blad", n["powod_brak_linii_wyniku"], tekst)
