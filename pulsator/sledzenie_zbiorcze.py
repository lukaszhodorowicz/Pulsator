"""Przepinanie wielu wpisów crona na nakładkę naraz: jeden odczyt, jedna kopia i jeden zapis."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.sciezka_nakladki import wywolanie_nakladki
from pulsator.sledzenie import (
    KATALOG_KOPII,
    BladSledzenia,
    kopia_crontaba,
    odczytaj_crontab,
    zapisz_crontab,
)
from pulsator.sterowanie.cron import DOPISEK
from pulsator.system import Polecenia
from pulsator.zegar import Zegar
from pulsator.zrodla.cron import RozbityWiersz, rozbierz_wiersz_crona

BEZ_WIERSZA = "sledz_wstrzymany_bez_wiersza"


@dataclass(frozen=True)
class Pozycja:
    """Automat na liście okna albo wyniku; `powod` to klucz napisu z pl.json."""

    id: str
    nazwa: str
    powod: str | None = None

    def do_slownika(self) -> dict[str, str]:
        dane = {"id": self.id, "nazwa": self.nazwa}
        return dane | {"powod": napisy()[self.powod]} if self.powod else dane


def _slowniki(pozycje: Sequence[Pozycja]) -> list[dict[str, str]]:
    return [p.do_slownika() for p in pozycje]


@dataclass(frozen=True)
class PodgladZbiorczy:
    """To, co pokaże okno potwierdzenia: co się przepnie, co nie i gdzie trafi kopia."""

    do_przepiecia: list[Pozycja]
    pominiete: list[Pozycja]
    katalog_kopii: Path

    def do_slownika(self) -> dict[str, Any]:
        return {
            "do_przepiecia": _slowniki(self.do_przepiecia),
            "pominiete": _slowniki(self.pominiete),
            "katalog_kopii": str(self.katalog_kopii),
        }


@dataclass(frozen=True)
class WynikZbiorczy:
    sledzone: list[Pozycja]
    pominiete: list[Pozycja]
    bledy: list[Pozycja]
    kopia: Path | None

    def do_slownika(self) -> dict[str, Any]:
        return {
            "sledzone": _slowniki(self.sledzone),
            "pominiete": _slowniki(self.pominiete),
            "bledy": _slowniki(self.bledy),
            "kopia": str(self.kopia) if self.kopia else None,
        }


@dataclass(frozen=True)
class _Wiersz:
    """Wiersz crontaba jednego automatu; wstrzymany przez panel to `#<wiersz> # pulsator-…`."""

    nr: int
    tresc: str
    rozbity: RozbityWiersz
    wstrzymany: bool


@dataclass(frozen=True)
class _Zmiana:
    automat: Automat
    wstrzymany: bool
    oryginalny_wiersz: str | None = None
    oryginalne_polecenie: str | None = None


def _wiersze_automatow(wiersze: Sequence[str]) -> dict[str, list[_Wiersz]]:
    """Wiersze crontaba według id automatu, razem z wierszami wstrzymanymi przez panel."""
    mapa: dict[str, list[_Wiersz]] = {}
    for nr, z_koncem in enumerate(wiersze):
        surowy = z_koncem.rstrip("\r\n")
        wstrzymany = surowy.startswith("#") and surowy.endswith(DOPISEK)
        tresc = surowy[1 : -len(DOPISEK)] if wstrzymany else surowy
        rozbity = rozbierz_wiersz_crona(tresc)
        if rozbity is not None:
            mapa.setdefault(rozbity.id, []).append(_Wiersz(nr, tresc, rozbity, wstrzymany))
    return mapa


def _crontab(polecenia: Polecenia) -> str:
    """Treść crontaba; użytkownik bez crontaba ma pusty, więc każdy automat będzie bez wiersza."""
    try:
        return odczytaj_crontab(polecenia)
    except BladSledzenia as blad:
        if blad.klucz != "brak_wpisu_w_crontabie":
            raise
        return ""


def _brak_wiersza(automat: Automat) -> Pozycja:
    """Automat bez wiersza w crontabie: wstrzymany jest pominięty, zwykły to błąd."""
    powod = BEZ_WIERSZA if automat.wstrzymany else "brak_wpisu_w_crontabie"
    return Pozycja(automat.id, automat.nazwa, powod)


def podglad_sledzenia(baza: Baza, polecenia: Polecenia) -> PodgladZbiorczy:
    """Widoczne automaty crona bez śledzenia: które da się przepiąć, a które nie i dlaczego.

    Tylko czyta crontab. Automat wstrzymany przez panel da się przepiąć, gdy jego wyłączony
    wiersz jest w crontabie: dostaje nakładkę i zostaje wstrzymany.
    """
    katalog = baza.sciezka.parent / KATALOG_KOPII
    kandydaci = [
        a for a in baza.automaty() if a.zrodlo == "cron" and not a.sledzony and not a.schowany
    ]
    if not kandydaci:
        return PodgladZbiorczy([], [], katalog)
    mapa = _wiersze_automatow(_crontab(polecenia).splitlines())
    kandydaci.sort(key=lambda a: a.nazwa.lower())
    return PodgladZbiorczy(
        [Pozycja(a.id, a.nazwa) for a in kandydaci if a.id in mapa],
        [_brak_wiersza(a) for a in kandydaci if a.id not in mapa],
        katalog,
    )


def _z_nakladka(wiersz: _Wiersz, program: str, koniec: str) -> str:
    """Wiersz z poleceniem zamienionym na nakładkę; wstrzymany zostaje wstrzymany."""
    r = wiersz.rozbity
    nowy = f"{r.prefiks}{wywolanie_nakladki(program, r.id)}{r.komentarz_sufiks}"
    return (f"#{nowy}{DOPISEK}" if wiersz.wstrzymany else nowy) + koniec


def _potwierdzony(wpisy: Sequence[_Wiersz], wstrzymany: bool) -> bool:
    """Automat ma wiersz z nakładką (wyłączony tylko, gdy był wstrzymany) i żadnego bez niej."""
    nakladki = [w for w in wpisy if w.rozbity.nakladka]
    return len(nakladki) == len(wpisy) and any(w.wstrzymany == wstrzymany for w in nakladki)


def sledz_wszystkie(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    identyfikatory: Sequence[str],
    program: str = "pulsator",
) -> WynikZbiorczy:
    """Przepina wskazane automaty crona na nakładkę w jednym zapisie crontaba (S45).

    Jeden odczyt, jedna kopia, zamiana wierszy w pamięci, jeden zapis i odczyt po zapisie.
    Baza dostaje sledzony = 1 i oryginalny wiersz tylko dla automatów, które ten odczyt
    potwierdził. Błąd jednego automatu nie zatrzymuje reszty; nieudany zapis crontaba
    zgłasza BladSledzenia i niczego w bazie nie zmienia.
    """
    stary = _crontab(polecenia)
    wiersze = stary.splitlines(keepends=True)
    mapa = _wiersze_automatow(wiersze)
    pominiete: list[Pozycja] = []
    bledy: list[Pozycja] = []
    zmiany: list[_Zmiana] = []
    usuwane: set[int] = set()
    for automat_id in dict.fromkeys(identyfikatory):
        automat = baza.automat(automat_id)
        if automat is None:
            bledy.append(Pozycja(automat_id, automat_id, "nie_znaleziono_automatu"))
            continue
        if automat.zrodlo != "cron":
            bledy.append(Pozycja(automat.id, automat.nazwa, "sledz_tylko_cron"))
            continue
        wpisy = mapa.get(automat.id, [])
        if not wpisy:
            brak = _brak_wiersza(automat)
            (pominiete if brak.powod == BEZ_WIERSZA else bledy).append(brak)
            continue
        nakladki = [w for w in wpisy if w.rozbity.nakladka]
        zwykle = [w for w in wpisy if not w.rozbity.nakladka]
        if not zwykle:  # już przepięty: wystarczy znacznik w bazie
            zmiany.append(_Zmiana(automat, nakladki[0].wstrzymany))
            continue
        pierwszy = zwykle[0]
        # Wiersz bez nakładki obok wiersza z nakładką to dubel i znika, jak przy jednym automacie.
        usuwane.update(w.nr for w in zwykle)
        if not nakladki:
            koniec = wiersze[pierwszy.nr][len(wiersze[pierwszy.nr].rstrip("\r\n")) :]
            wiersze[pierwszy.nr] = _z_nakladka(pierwszy, program, koniec)
            usuwane.discard(pierwszy.nr)
        zmiany.append(
            _Zmiana(
                automat,
                (nakladki[0] if nakladki else pierwszy).wstrzymany,
                pierwszy.tresc,
                pierwszy.rozbity.polecenie,
            )
        )
    nowy = "".join(w for nr, w in enumerate(wiersze) if nr not in usuwane)
    kopia: Path | None = None
    if nowy != stary:
        kopia = kopia_crontaba(baza.sciezka.parent, stary, zegar)
        zapisz_crontab(polecenia, nowy)
        mapa = _wiersze_automatow(odczytaj_crontab(polecenia).splitlines())
    sledzone: list[Pozycja] = []
    with baza.polaczenie:
        for z in zmiany:
            a = z.automat
            if not _potwierdzony(mapa.get(a.id, []), z.wstrzymany):
                bledy.append(Pozycja(a.id, a.nazwa, "nie_przepieto_wpisu"))
                continue
            if z.oryginalny_wiersz is None:
                baza.polaczenie.execute("UPDATE automat SET sledzony = 1 WHERE id = ?", (a.id,))
            else:
                baza.polaczenie.execute(
                    "INSERT OR REPLACE INTO sledzenie_cron (automat_id, oryginalny_wiersz)"
                    " VALUES (?, ?)",
                    (a.id, z.oryginalny_wiersz),
                )
                baza.polaczenie.execute(
                    "UPDATE automat SET sledzony = 1, polecenie = ? WHERE id = ?",
                    (z.oryginalne_polecenie, a.id),
                )
            sledzone.append(Pozycja(a.id, a.nazwa))
    return WynikZbiorczy(sledzone, pominiete, bledy, kopia)
