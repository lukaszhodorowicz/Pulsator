"""Nakładka przebiegu `pulsator uruchom <id>`: start, polecenie z limitem czasu, zapis wyniku."""

from dataclasses import dataclass, replace
from datetime import timedelta

from pulsator.baza import Baza
from pulsator.model import Przebieg, Wynik
from pulsator.napisy import napisy
from pulsator.sesja_agenta import Ocena, ocen_sesje, polecenie_powloki, polecenie_sesji
from pulsator.system import Polecenia, WynikPolecenia
from pulsator.zegar import Zegar

LIMIT_MIN = 60
KLUCZ_LIMITU = "limit_przebiegu_min"
LINII_WYDRUKU = 200


@dataclass(frozen=True)
class Zwrot:
    wynik: Wynik
    powod: str | None = None


def limit_s(baza: Baza, minuty: float | None = None) -> float:
    """Limit czasu przebiegu: podany, z ustawień bazy albo domyślne 60 minut."""
    if minuty is None:
        try:
            minuty = float(baza.ustawienie(KLUCZ_LIMITU, str(LIMIT_MIN)))
        except ValueError:
            minuty = LIMIT_MIN
    return minuty * 60


def ostatnie_linie(tekst: str, ile: int = LINII_WYDRUKU) -> str:
    return "\n".join(tekst.rstrip("\n").splitlines()[-ile:])


def _ocena_skryptu(wynik: WynikPolecenia) -> Ocena:
    if wynik.kod == 0:
        return Ocena("udany", None, wynik.wyjscie)
    return Ocena("blad", napisy()["powod_kod_wyjscia"].format(kod=wynik.kod), wynik.wyjscie)


def uruchom_automat(
    baza: Baza, polecenia: Polecenia, zegar: Zegar, automat_id: str, limit: float
) -> Zwrot:
    """Uruchamia automat raz i zapisuje przebieg; `limit` w sekundach."""
    n = napisy()
    automat = baza.automat(automat_id)
    if automat is None:
        return Zwrot("blad", n["powod_brak_automatu"].format(id=automat_id))
    start = zegar.teraz()
    poczatek = Przebieg(automat_id, start, "ruszyl", pochodzenie="nakladka")
    numer = baza.zacznij_przebieg(poczatek, start - timedelta(seconds=limit))
    if numer is None:
        powod = n["powod_pominiety"]
        baza.dodaj_przebieg(
            replace(poczatek, wynik="pominiety", koniec=start, czas_s=0.0, powod=powod)
        )
        return Zwrot("pominiety", powod)

    if automat.skill:
        wynik = polecenia.uruchom(polecenie_sesji(automat), "utf-8", limit_s=limit)
        ocena = ocen_sesje(wynik.kod, wynik.wyjscie)
    else:
        wynik = polecenia.uruchom(polecenie_powloki(automat.polecenie), limit_s=limit)
        ocena = _ocena_skryptu(wynik)
    if wynik.przekroczony_czas:
        ocena = replace(ocena, wynik="blad", powod=n["powod_przekroczony_czas"])

    koniec = zegar.teraz()
    wydruk = "\n".join(t for t in (ocena.tekst.rstrip("\n"), wynik.blad.rstrip("\n")) if t)
    baza.zakoncz_przebieg(
        numer,
        replace(
            poczatek,
            wynik=ocena.wynik,
            koniec=koniec,
            kod=wynik.kod,
            czas_s=(koniec - start).total_seconds(),
            powod=ocena.powod,
            koniec_wydruku=ostatnie_linie(wydruk),
        ),
    )
    return Zwrot(ocena.wynik, ocena.powod)
