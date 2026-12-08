"""Walidacja pory automatu z panelu i zamiana na wzór crona oraz opis słowami."""

import re
from dataclasses import dataclass
from typing import Any

from pulsator.harmonogram.pora import Pora as PoraHarmonogramu
from pulsator.model import Automat
from pulsator.opis_pory import opis_w_jezyku
from pulsator.zrodla.wzor_crona import JEZYK_OPISU, WzorCrona

WZOR_GODZINY = re.compile(r"^(\d{1,2}):(\d{2})$")
DNI_NA_CRON = {
    "pn": 1,
    "wt": 2,
    "sr": 3,
    "śr": 3,
    "cz": 4,
    "pt": 5,
    "sb": 6,
    "nd": 0,
}
PORZADEK_DNI = {1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 0: 6}


class BladPory(ValueError):
    """Nieprawidłowa pora automatu; `klucz` wskazuje komunikat w pulsator/napisy/pl.json."""

    def __init__(self, klucz: str) -> None:
        super().__init__(klucz)
        self.klucz = klucz


@dataclass(frozen=True)
class Pora:
    wzor: str
    slowami: str


def _rozbierz_godzine(wartosc: Any) -> tuple[int, int]:
    if not isinstance(wartosc, str):
        raise BladPory("blad_pory_godzina")
    dopasowanie = WZOR_GODZINY.match(wartosc.strip())
    if not dopasowanie:
        raise BladPory("blad_pory_godzina")
    godz, minuta = int(dopasowanie.group(1)), int(dopasowanie.group(2))
    if not (0 <= godz <= 23 and 0 <= minuta <= 59):
        raise BladPory("blad_pory_godzina")
    return godz, minuta


def _wzor_co(dane: dict[str, Any]) -> str:
    jednostka = dane.get("jednostka")
    if jednostka not in ("min", "godz"):
        raise BladPory("blad_pory_jednostka")
    ile = dane.get("co")
    if not isinstance(ile, int) or isinstance(ile, bool):
        raise BladPory("blad_pory_co")
    if jednostka == "min":
        if not 1 <= ile <= 59:
            raise BladPory("blad_pory_co_min")
        return "* * * * *" if ile == 1 else f"*/{ile} * * * *"
    if not 1 <= ile <= 23:
        raise BladPory("blad_pory_co_godz")
    return "0 * * * *" if ile == 1 else f"0 */{ile} * * *"


def _wzor_dni(dane: dict[str, Any]) -> str:
    godz, minuta = _rozbierz_godzine(dane.get("godzina"))
    surowe = dane.get("dni")
    if not isinstance(surowe, list) or not surowe:
        raise BladPory("blad_pory_dni_puste")
    numery: set[int] = set()
    for wpis in surowe:
        if not isinstance(wpis, str):
            raise BladPory("blad_pory_dzien")
        numer = DNI_NA_CRON.get(wpis.strip().lower())
        if numer is None:
            raise BladPory("blad_pory_dzien")
        numery.add(numer)
    uporzadkowane = sorted(numery, key=lambda d: PORZADEK_DNI[d])
    return f"{minuta} {godz} * * {','.join(str(d) for d in uporzadkowane)}"


def rozbierz_pore(dane: Any) -> Pora:
    """Waliduje słownik pory (codziennie / co N min albo godz / w wybrane dni) i daje wzór crona."""
    if not isinstance(dane, dict):
        raise BladPory("blad_pory_nieprawidlowa")
    tryb = dane.get("tryb")
    if tryb in ("dzien", "codziennie"):
        godz, minuta = _rozbierz_godzine(dane.get("godzina"))
        wzor = f"{minuta} {godz} * * *"
    elif tryb == "co":
        wzor = _wzor_co(dane)
    elif tryb == "dni":
        wzor = _wzor_dni(dane)
    else:
        raise BladPory("blad_pory_tryb")
    return Pora(wzor=wzor, slowami=WzorCrona.z_tekstu(wzor).slowami(JEZYK_OPISU))


def kiedy_do_panelu(automat: Automat) -> str:
    """Opis pory do wyświetlenia w bieżącym języku panelu.

    Automatowi Pulsatora liczy go od nowa ze wzoru; opisy innych źródeł (w bazie po polsku,
    starsze wiersze także po angielsku) przekłada `opis_w_jezyku` bez ponownego zbierania.
    """
    opis = automat.harmonogram_slowami
    if automat.zrodlo == "pulsator" and opis:
        try:
            wzor = PoraHarmonogramu.z_opisu(opis).na_cron()
            return WzorCrona.z_tekstu(wzor).slowami()
        except ValueError:
            pass
    return opis_w_jezyku(opis)
