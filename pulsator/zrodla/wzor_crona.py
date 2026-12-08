"""Wzór crona: rozbiór pięciu pól, następny i poprzedni termin w strefie komputera, opis słowami."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo

from pulsator.napisy import napisy

SKROTY = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}
PRZY_STARCIE = "@reboot"
NAZWY_MIESIECY = [str(x) for x in "jan feb mar apr may jun jul aug sep oct nov dec".split()]
NAZWY_DNI = [str(x) for x in "sun mon tue wed thu fri sat".split()]
ZAKRESY = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
HORYZONT_DNI = 366 * 8
# Opis pory w bazie jest po polsku; panel przekłada go przy wyświetlaniu (pulsator/opis_pory.py).
JEZYK_OPISU = "pl"


class BladWzoru(ValueError):
    """Wiersz crontaba ma wzór, którego cron nie zrozumie."""


def _liczba(tekst: str, nazwy: list[str], dol: int) -> int:
    if tekst in nazwy:
        return nazwy.index(tekst) + dol
    if not tekst.isdigit():
        raise BladWzoru(f"niezrozumiałe pole: {tekst!r}")
    return int(tekst)


def _pole(tekst: str, dol: int, gora: int, nazwy: list[str]) -> frozenset[int]:
    wynik: set[int] = set()
    for czesc in tekst.lower().split(","):
        zakres, ukosnik, krok_t = czesc.partition("/")
        krok = int(krok_t) if krok_t.isdigit() else 0
        if ukosnik and krok < 1:
            raise BladWzoru(f"zły krok: {czesc!r}")
        if zakres == "*":
            a, b = dol, gora
        elif "-" in zakres:
            a_t, b_t = zakres.split("-", 1)
            a, b = _liczba(a_t, nazwy, dol), _liczba(b_t, nazwy, dol)
        else:
            a = _liczba(zakres, nazwy, dol)
            b = gora if ukosnik else a
        if not dol <= a <= b <= gora:
            raise BladWzoru(f"poza zakresem: {czesc!r}")
        wynik.update(range(a, b + 1, krok or 1))
    return frozenset(wynik)


def _lokalnie(chwila: datetime, strefa: tzinfo | None) -> datetime:
    """Czas zegarowy komputera bez strefy; brak strefy = strefa systemu."""
    return chwila.astimezone(strefa).replace(tzinfo=None)


def _strefowo(chwila: datetime, strefa: tzinfo | None) -> datetime:
    return chwila.replace(tzinfo=strefa) if strefa else chwila.astimezone()


def _co_ile(zbior: frozenset[int], gora: int) -> int | None:
    """Krok n, gdy zbiór to dokładnie 0, n, 2n, ... do górnej granicy."""
    for n in range(1, gora + 1):
        if zbior == frozenset(range(0, gora + 1, n)):
            return n
    return None


def _co_ile_od(zbior: frozenset[int], gora: int) -> tuple[int, int] | None:
    """Początek i krok, gdy zbiór to dokładnie p, p+n, p+2n, ... do granicy, przy 0 < p < n."""
    if len(zbior) < 2:
        return None
    poczatek = min(zbior)
    krok = sorted(zbior)[1] - poczatek
    if 0 < poczatek < krok and zbior == frozenset(range(poczatek, gora + 1, krok)):
        return poczatek, krok
    return None


def klucz_godzin(n: int) -> str:
    """Klucz napisu »co n godziny/godzin« według polskiej odmiany liczebnika."""
    return (
        "kiedy_co_n_godziny"
        if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)
        else ("kiedy_co_n_godzin")
    )


@dataclass(frozen=True)
class WzorCrona:
    tekst: str
    minuty: frozenset[int] = frozenset()
    godziny: frozenset[int] = frozenset()
    dni: frozenset[int] = frozenset()
    miesiace: frozenset[int] = frozenset()
    dni_tygodnia: frozenset[int] = frozenset()
    dzien_dowolny: bool = True
    tydzien_dowolny: bool = True
    przy_starcie: bool = False

    @classmethod
    def z_tekstu(cls, tekst: str) -> "WzorCrona":
        tekst = " ".join(tekst.split())
        if tekst == PRZY_STARCIE:
            return cls(tekst, przy_starcie=True)
        if tekst.startswith("@") and tekst not in SKROTY:
            raise BladWzoru(f"nieznany skrót: {tekst!r}")
        pola = SKROTY.get(tekst, tekst).split()
        if len(pola) != 5:
            raise BladWzoru(f"wzór ma {len(pola)} pól zamiast 5: {tekst!r}")
        nazwy: list[list[str]] = [[], [], [], NAZWY_MIESIECY, NAZWY_DNI]
        zbiory = [
            _pole(p, dol, gora, n) for p, (dol, gora), n in zip(pola, ZAKRESY, nazwy, strict=True)
        ]
        tydzien = frozenset(d % 7 for d in zbiory[4])
        return cls(
            tekst,
            zbiory[0],
            zbiory[1],
            zbiory[2],
            zbiory[3],
            tydzien,
            dzien_dowolny=pola[2].startswith("*"),
            tydzien_dowolny=pola[4].startswith("*"),
        )

    def pasuje_dzien(self, d: date) -> bool:
        if d.month not in self.miesiace:
            return False
        w_miesiacu = d.day in self.dni
        w_tygodniu = d.isoweekday() % 7 in self.dni_tygodnia
        if self.dzien_dowolny or self.tydzien_dowolny:
            return w_miesiacu and w_tygodniu
        return w_miesiacu or w_tygodniu

    def pasuje(self, chwila: datetime, strefa: tzinfo | None = None) -> bool:
        lok = _lokalnie(chwila, strefa)
        return (
            not self.przy_starcie
            and self.pasuje_dzien(lok.date())
            and lok.hour in self.godziny
            and lok.minute in self.minuty
        )

    def _terminy(self, od: datetime, krok: int) -> Iterator[datetime]:
        """Terminy wzoru od chwili `od` (włącznie) w przód (krok 1) albo wstecz (krok -1)."""
        godziny = sorted(self.godziny, reverse=krok < 0)
        minuty = sorted(self.minuty, reverse=krok < 0)
        for i in range(HORYZONT_DNI):
            d = od.date() + timedelta(days=i * krok)
            if not self.pasuje_dzien(d):
                continue
            for g in godziny:
                if i == 0 and (g - od.hour) * krok < 0:
                    continue  # godziny pierwszego dnia przed `od` pomijam bez liczenia minut
                for m in minuty:
                    if i == 0 and g == od.hour and (m - od.minute) * krok < 0:
                        continue
                    t = datetime.combine(d, time(g, m))
                    if (t - od) * krok >= timedelta(0):
                        yield t

    def nastepny(self, od: datetime, strefa: tzinfo | None = None) -> datetime | None:
        """Pierwszy termin po chwili `od`."""
        if self.przy_starcie:
            return None
        start = _lokalnie(od, strefa).replace(second=0, microsecond=0) + timedelta(minutes=1)
        t = next(self._terminy(start, 1), None)
        return _strefowo(t, strefa) if t else None

    def poprzedni(self, od: datetime, strefa: tzinfo | None = None) -> datetime | None:
        """Ostatni termin nie później niż chwila `od`."""
        if self.przy_starcie:
            return None
        koniec = _lokalnie(od, strefa).replace(second=0, microsecond=0)
        t = next(self._terminy(koniec, -1), None)
        return _strefowo(t, strefa) if t else None

    def slowami(self, jezyk: str | None = None) -> str:
        """Harmonogram w podanym (domyślnie bieżącym) języku; »wg crona: <wzór>«, gdy brak formy."""
        n = napisy(jezyk)
        if self.przy_starcie:
            return n["kiedy_przy_starcie"]
        kazdy_dzien = self.dzien_dowolny and self.tydzien_dowolny and len(self.miesiace) == 12
        wszystkie_godziny = len(self.godziny) == 24
        co_min = _co_ile(self.minuty, 59)
        if kazdy_dzien and wszystkie_godziny and co_min:
            if co_min == 1:
                return n["kiedy_co_minute"]
            return n["kiedy_co_n_min"].format(n=co_min)
        if kazdy_dzien and wszystkie_godziny and (od_min := _co_ile_od(self.minuty, 59)):
            return n["kiedy_co_n_min_od"].format(od=od_min[0], n=od_min[1])
        if len(self.minuty) != 1:
            return self._wg_crona(n)
        (minuta,) = self.minuty
        co_godz = _co_ile(self.godziny, 23)
        if kazdy_dzien and co_godz == 1:
            return n["kiedy_co_godzine"]
        if kazdy_dzien and co_godz:
            return n[klucz_godzin(co_godz)].format(n=co_godz)
        if len(self.godziny) > 4:
            return self._wg_crona(n)
        if len(self.miesiace) != 12:
            return self._w_miesiacu_slowami(n, minuta)
        godzina = ", ".join(f"{g:02d}:{minuta:02d}" for g in sorted(self.godziny))
        return self._dni_slowami(n, kazdy_dzien, godzina)

    def _wg_crona(self, n: dict[str, str]) -> str:
        return n["kiedy_wg_crona"].format(wzor=self.tekst)

    def _w_miesiacu_slowami(self, n: dict[str, str], minuta: int) -> str:
        """Opis wzoru z jednym miesiącem: dni miesiąca, codziennie albo dni tygodnia w miesiącu."""
        if len(self.miesiace) != 1:
            return self._wg_crona(n)
        (miesiac,) = self.miesiace
        godzina = ", ".join(f"{g}:{minuta:02d}" for g in sorted(self.godziny))
        caly_miesiac = self.dzien_dowolny and len(self.dni) == 31
        caly_tydzien = self.tydzien_dowolny and len(self.dni_tygodnia) == 7
        w_miesiacu = n[f"kiedy_w_miesiacu_{miesiac}"]
        if caly_miesiac and caly_tydzien:
            return n["kiedy_codziennie_w_miesiacu"].format(w_miesiacu=w_miesiacu, godzina=godzina)
        if caly_miesiac and not self.tydzien_dowolny:
            dni = self._dni_tygodnia_slowami(n)
            return n["kiedy_w_dni_w_miesiacu"].format(
                dni=dni, w_miesiacu=w_miesiacu, godzina=godzina
            )
        if caly_tydzien and not self.dzien_dowolny and len(self.dni) <= 4:
            numery = [str(d) for d in sorted(self.dni)]
            dni = (
                numery[0]
                if len(numery) == 1
                else n["kiedy_lista_i"].format(poczatek=", ".join(numery[:-1]), ostatni=numery[-1])
            )
            miesiaca = n[f"kiedy_miesiaca_{miesiac}"]
            return n["kiedy_dni_miesiaca"].format(dni=dni, miesiaca=miesiaca, godzina=godzina)
        return self._wg_crona(n)

    def _dni_tygodnia_slowami(self, n: dict[str, str]) -> str:
        if self.dni_tygodnia == frozenset(range(1, 6)):
            return n["kiedy_dni_robocze"]
        kolejnosc = sorted(self.dni_tygodnia, key=lambda d: (d + 6) % 7)
        return ", ".join(n[f"kiedy_dzien_{d}"] for d in kolejnosc)

    def _dni_slowami(self, n: dict[str, str], kazdy_dzien: bool, godzina: str) -> str:
        if kazdy_dzien:
            return n["kiedy_codziennie"].format(godzina=godzina)
        if self.dzien_dowolny and not self.tydzien_dowolny:
            dni = self._dni_tygodnia_slowami(n)
            return n["kiedy_w_dni"].format(dni=dni, godzina=godzina)
        if self.tydzien_dowolny and not self.dzien_dowolny and len(self.dni) == 1:
            (dzien,) = self.dni
            return n["kiedy_dzien_miesiaca"].format(dzien=dzien, godzina=godzina)
        return self._wg_crona(n)
