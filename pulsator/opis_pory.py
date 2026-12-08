"""Opis pory automatu w języku panelu: rozbiera zapisany opis (pl albo en) i składa go z napisów."""

import re
from functools import cache
from string import Formatter
from typing import Any

from pulsator.napisy import napisy
from pulsator.napisy.jezyk import JEZYKI, biezacy_jezyk
from pulsator.zrodla.wzor_crona import klucz_godzin

LICZBA = r"\d+"
GODZINA = r"\d{1,2}:(?:\d{2}|xx)(?:, \d{1,2}:\d{2})*"
POLA_LICZB = ("n", "od", "dzien", "miesiac", "minuta")
POLA_TEKSTU = {"wzor": r".+", "czas": r"\S.*", "pora": r".+", "baza": r".+"}

# Rodziny słów: pole szablonu przyjmuje jedno słowo z rodziny (albo listę po przecinku).
RODZINY: dict[str, tuple[str, ...]] = {
    "dzien_tygodnia": tuple(f"kiedy_dzien_tygodnia_{d}" for d in range(7)),
    "skrot": ("kiedy_skrot_robocze", *(f"kiedy_skrot_{d}" for d in range(7))),
    "w_dni": ("kiedy_dni_robocze", *(f"kiedy_dzien_{d}" for d in range(7))),
    "w_miesiacu": tuple(f"kiedy_w_miesiacu_{m}" for m in range(1, 13)),
    "miesiaca": tuple(f"kiedy_miesiaca_{m}" for m in range(1, 13)),
    "typ": (
        "kiedy_windows_codziennie",
        "kiedy_windows_co_tydzien",
        "kiedy_windows_co_miesiac",
        "kiedy_windows_jednorazowo",
        "kiedy_windows_przy_logowaniu",
        "kiedy_windows_przy_starcie",
    ),
}
POLA_RODZIN = {"dzien_tygodnia": "dzien_tygodnia", "w_miesiacu": "w_miesiacu", "typ": "typ"}
POLA_RODZIN |= {"miesiaca": "miesiaca"}
POLA_LIST = {"skroty": "skrot", "dni": "w_dni"}
# Skróty dni z okna nowego automatu (harmonogram/pora.py), których nie ma w napisach.
ALIASY = {"pl": {"cz": "kiedy_skrot_4", "sb": "kiedy_skrot_6"}}

# Pora wewnątrz opisu launchd: sama godzina albo jeden z tych szablonów.
PORY = ("kiedy_co_minute", "kiedy_co_godzine", "kiedy_co_godzine_od")
CZESCI = (
    "kiedy_przy_starcie",
    "kiedy_co_minute",
    "kiedy_co_n_min",
    "kiedy_co_n_min_od",
    "kiedy_co_godzine",
    "kiedy_co_n_godziny",
    "kiedy_co_n_godzin",
    "kiedy_codziennie",
    "kiedy_w_dni",
    "kiedy_dzien_miesiaca",
    "kiedy_wg_crona",
    "kiedy_dni_miesiaca",
    "kiedy_codziennie_w_miesiacu",
    "kiedy_w_dni_w_miesiacu",
    "kiedy_co_sekunde",
    "kiedy_co_n_s",
    "kiedy_co_dzien",
    "kiedy_co_n_dni",
    "kiedy_co_n_godz",
    "kiedy_co_godzine_od",
    "kiedy_ciagly",
    "kiedy_przy_logowaniu",
    "kiedy_codziennie_o",
    "kiedy_w_dni_skroty",
    "kiedy_skroty",
    "kiedy_dzien_tygodnia_pora",
    "kiedy_data",
    "kiedy_data_dzien_tygodnia",
    "kiedy_miesiac_pora",
    "kiedy_miesiac_codziennie",
    "kiedy_miesiac_dzien_tygodnia",
    "kiedy_dzien_miesiaca_pora",
    "kiedy_dzien_miesiaca_tydzien",
    "kiedy_windows",
)
ODMIANA_GODZIN = ("kiedy_co_n_godziny", "kiedy_co_n_godzin")


@cache
def _slowa(rodzina: str, jezyk: str) -> dict[str, str]:
    """Słowo rodziny w języku → klucz napisu."""
    n = napisy(jezyk)
    slowa = {n[k]: k for k in RODZINY[rodzina]}
    slowa.update({s: k for s, k in ALIASY.get(jezyk, {}).items() if k in RODZINY[rodzina]})
    return slowa


def _alternatywa(rodzina: str, jezyk: str) -> str:
    slowa = sorted(_slowa(rodzina, jezyk), key=len, reverse=True)
    return "(?:" + "|".join(re.escape(s) for s in slowa) + ")"


def _wzor_pola(nazwa: str, jezyk: str) -> str:
    if nazwa in POLA_LICZB:
        return LICZBA
    if nazwa == "godzina":
        return GODZINA
    if nazwa in POLA_TEKSTU:
        return POLA_TEKSTU[nazwa]
    if nazwa in POLA_RODZIN:
        return _alternatywa(POLA_RODZIN[nazwa], jezyk)
    if nazwa == "dni":
        a = _alternatywa("w_dni", jezyk)
        lacznik = re.escape(napisy(jezyk)["kiedy_lista_i"].format(poczatek="", ostatni=""))
        return rf"(?:{a}(?:, {a})*|\d+(?:, \d+)*(?:{lacznik}\d+)?)"
    a = _alternatywa(POLA_LIST[nazwa], jezyk)
    return rf"{a}(?:, {a})*"


@cache
def _wzor(klucz: str, jezyk: str) -> re.Pattern[str]:
    """Szablon napisu jako wyrażenie: tekst dosłownie, pola jako nazwane grupy."""
    czesci: list[str] = []
    for tekst, pole, _, _ in Formatter().parse(napisy(jezyk)[klucz]):
        czesci.append(re.escape(tekst))
        if pole:
            czesci.append(f"(?P<{pole}>{_wzor_pola(pole, jezyk)})")
    return re.compile("".join(czesci))


def _lista(wartosc: str, rodzina: str, zrodlo: str, cel: str) -> str | None:
    slowa = _slowa(rodzina, zrodlo)
    klucze = [slowa.get(s) for s in wartosc.split(", ")]
    if any(k is None for k in klucze):
        return None
    n = napisy(cel)
    return ", ".join(n[k] for k in klucze if k)


def _dni(wartosc: str, zrodlo: str, cel: str) -> str | None:
    """Dni tygodnia (»w poniedziałki, w środy«) albo numery dni miesiąca (»1, 15 i 28«)."""
    if not wartosc[:1].isdigit():
        return _lista(wartosc, "w_dni", zrodlo, cel)
    lacznik = napisy(zrodlo)["kiedy_lista_i"].format(poczatek="", ostatni="")
    poczatek, znaleziony, ostatni = wartosc.rpartition(lacznik)
    if not znaleziony:
        return wartosc
    return napisy(cel)["kiedy_lista_i"].format(poczatek=poczatek, ostatni=ostatni)


def _pole(nazwa: str, wartosc: str, zrodlo: str, cel: str) -> str | None:
    """Wartość pola w języku docelowym; None, gdy wartość nie pasuje do pola."""
    if nazwa in POLA_RODZIN:
        return _lista(wartosc, POLA_RODZIN[nazwa], zrodlo, cel)
    if nazwa == "skroty":
        return _lista(wartosc, "skrot", zrodlo, cel)
    if nazwa == "dni":
        return _dni(wartosc, zrodlo, cel)
    if nazwa == "pora":
        return _pora(wartosc, zrodlo, cel)
    if nazwa == "baza":
        return _czesci(wartosc, cel)
    return wartosc


def _szablon(klucz: str, tekst: str, zrodlo: str, cel: str) -> str | None:
    dopasowanie = _wzor(klucz, zrodlo).fullmatch(tekst)
    if not dopasowanie:
        return None
    pola: dict[str, str] = {}
    for nazwa, wartosc in dopasowanie.groupdict().items():
        przelozone = _pole(nazwa, wartosc, zrodlo, cel)
        if przelozone is None:
            return None
        pola[nazwa] = przelozone
    if klucz in ODMIANA_GODZIN:
        klucz = klucz_godzin(int(pola["n"]))
    return napisy(cel)[klucz].format(**pola)


def _pora(tekst: str, zrodlo: str, cel: str) -> str | None:
    if re.fullmatch(GODZINA, tekst):
        return tekst
    for klucz in PORY:
        if (wynik := _szablon(klucz, tekst, zrodlo, cel)) is not None:
            return wynik
    return None


def _czesc(tekst: str, cel: str) -> str | None:
    """Jedna część opisu (bez »; «) w języku docelowym; None, gdy żaden szablon nie pasuje."""
    if re.fullmatch(GODZINA, tekst):
        return tekst
    for zrodlo in JEZYKI:
        if (typ := _lista(tekst, "typ", zrodlo, cel)) is not None:
            return typ
        for klucz in CZESCI:
            if (wynik := _szablon(klucz, tekst, zrodlo, cel)) is not None:
                return wynik
    return None


def _czesci(tekst: str, cel: str) -> str:
    """Części rozdzielone »; « osobno; nieznana część zostaje bez zmian."""
    return "; ".join(_czesc(c, cel) or c for c in tekst.split("; "))


def opis_w_jezyku(tekst: str, jezyk: str | None = None) -> str:
    """Opis pory z bazy albo migawki (po polsku lub angielsku) w podanym albo bieżącym języku.

    Liczby, godziny i wzory crona przechodzą bez zmian; nieznany opis zostaje, jak był.
    """
    if not tekst:
        return tekst
    cel = jezyk or biezacy_jezyk()
    for zrodlo in JEZYKI:
        if (wynik := _szablon("kiedy_z_logowaniem", tekst, zrodlo, cel)) is not None:
            return wynik
    return _czesci(tekst, cel)


def przeloz_kiedy(dane: dict[str, Any]) -> dict[str, Any]:
    """Stan albo szczegóły zdalnego komputera z opisami pory (»kiedy«) w bieżącym języku."""
    wynik = dict(dane)
    if isinstance(wynik.get("kiedy"), str):
        wynik["kiedy"] = opis_w_jezyku(wynik["kiedy"])
    for lista in ("automaty", "schowane"):
        wpisy = wynik.get(lista)
        if isinstance(wpisy, list):
            wynik[lista] = [przeloz_kiedy(w) if isinstance(w, dict) else w for w in wpisy]
    return wynik
