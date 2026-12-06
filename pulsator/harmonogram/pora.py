"""Trzy tryby pory automatu Pulsatora i walidacja identyfikatorów automatów."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pulsator.model import Automat

TrybPory = Literal["codziennie", "co_czas", "wybrane_dni"]
JednostkaCzasu = Literal["min", "godz"]
DzienTygodnia = Literal["pn", "wt", "sr", "cz", "pt", "sb", "nd"]

DNI_KOLEJNOSC: tuple[DzienTygodnia, ...] = ("pn", "wt", "sr", "cz", "pt", "sb", "nd")
DZIEN_NA_CRON: dict[DzienTygodnia, int] = {
    "nd": 0, "pn": 1, "wt": 2, "sr": 3, "cz": 4, "pt": 5, "sb": 6,
}  # fmt: skip
DZIEN_NA_SCHTASKS: dict[DzienTygodnia, str] = {
    "pn": "MON", "wt": "TUE", "sr": "WED", "cz": "THU", "pt": "FRI", "sb": "SAT", "nd": "SUN",
}  # fmt: skip
DZIEN_ETYKIETA: dict[DzienTygodnia, str] = {
    "pn": "pn", "wt": "wt", "sr": "śr", "cz": "cz", "pt": "pt", "sb": "sb", "nd": "nd",
}  # fmt: skip
_GRUPY_ALIASOW: tuple[tuple[DzienTygodnia, tuple[str, ...]], ...] = (
    ("pn", ("pn", "pon", "poniedziałek", "poniedzialek", "poniedziałki", "poniedzialki")),
    ("wt", ("wt", "wtorek", "wtorki")),
    ("sr", ("sr", "śr", "sroda", "środa", "srody", "środy")),
    ("cz", ("cz", "czw", "czwartek", "czwartki")),
    ("pt", ("pt", "piatek", "piątek", "piatki", "piątki")),
    ("sb", ("sb", "sob", "sobota", "soboty")),
    ("nd", ("nd", "niedz", "niedziela", "niedziele")),
)
ALIASY_DNI: dict[str, DzienTygodnia] = {
    alias: dzien for dzien, aliasy in _GRUPY_ALIASOW for alias in aliasy
}
PREFIKS_ID_PULSATORA = "pulsator:"
WZOR_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
WZOR_GODZINY = re.compile(r"^(\d{1,2}):(\d{2})$")
WZOR_CODZIENNIE = re.compile(r"^codziennie\s+(?:o\s+)?(\d{1,2}):(\d{2})$", re.IGNORECASE)
WZOR_CO_CZAS = re.compile(r"^co\s+(\d+)\s*(min\.?|minut[ya]?|godz\.?|godzin[ya]?)$", re.IGNORECASE)
WZOR_WYBRANE_DNI = re.compile(
    r"^(?:w\s+dni:\s*)?(.+?)\s+(?:o\s+)?(\d{1,2}):(\d{2})$", re.IGNORECASE
)


class BladHarmonogramu(RuntimeError):
    """Nie udało się zapisać albo zmienić automatu w harmonogramie systemu."""


class BladPory(ValueError):
    """Nieprawidłowa pora uruchomienia automatu."""


def klucz_wpisu_automatu(automat_id: str) -> str:
    """Zwraca bezpieczną część ID bez prefiksu `pulsator:` (do crona, pliku plist i schtasks).

    Przyjmuje `pulsator:<slug>` (format z `utworz_automat_ze_skilla`) oraz sam `<slug>`;
    odrzuca cudze prefiksy (np. `cron:...`, `launchd:...`) i niebezpieczne znaki.
    """
    if not automat_id:
        raise BladHarmonogramu(f"nieprawidłowy identyfikator automatu: {automat_id!r}")
    klucz = automat_id.removeprefix(PREFIKS_ID_PULSATORA)
    if not klucz or ".." in klucz or not WZOR_ID.fullmatch(klucz):
        raise BladHarmonogramu(f"nieprawidłowy identyfikator automatu: {automat_id!r}")
    return klucz


def sprawdz_id_automatu(automat_id: str) -> str:
    """Sprawdza identyfikator automatu Pulsatora i zwraca pełne ID do `pulsator uruchom <id>`."""
    klucz_wpisu_automatu(automat_id)
    return automat_id


def sprawdz_automat_pulsatora(automat: Automat) -> None:
    """Odmawia zapisu cudzych automatów; harmonogram zmienia tylko wpisy Pulsatora."""
    if automat.zrodlo != "pulsator":
        raise BladHarmonogramu(
            f"harmonogram nie zmienia cudzego automatu {automat.id!r} (źródło: {automat.zrodlo})"
        )
    sprawdz_id_automatu(automat.id)


def _parsuj_godzine(tekst: str) -> tuple[int, int]:
    dopasowanie = WZOR_GODZINY.fullmatch(tekst.strip())
    if not dopasowanie:
        raise BladPory(f"nieprawidłowa godzina: {tekst!r}")
    return int(dopasowanie.group(1)), int(dopasowanie.group(2))


def _normalizuj_dni(surowe: Sequence[str]) -> tuple[DzienTygodnia, ...]:
    wybrane: set[DzienTygodnia] = set()
    for element in surowe:
        klucz = element.strip().lower()
        for prefiks in ("we ", "w "):
            if klucz.startswith(prefiks):
                klucz = klucz[len(prefiks) :].strip()
        if klucz in ("dni robocze", "pn-pt"):
            wybrane.update(("pn", "wt", "sr", "cz", "pt"))
            continue
        dzien = ALIASY_DNI.get(klucz)
        if dzien is None:
            raise BladPory(f"nieznany dzień tygodnia: {element!r}")
        wybrane.add(dzien)
    if not wybrane:
        raise BladPory("wybierz co najmniej jeden dzień tygodnia")
    return tuple(d for d in DNI_KOLEJNOSC if d in wybrane)


@dataclass(frozen=True)
class Pora:
    """Pora uruchomienia w jednym z trzech trybów z okna nowego automatu."""

    tryb: TrybPory
    godzina: int | None = None
    minuta: int | None = None
    co: int | None = None
    jednostka: JednostkaCzasu | None = None
    dni: tuple[DzienTygodnia, ...] = ()

    def __post_init__(self) -> None:
        if self.tryb in ("codziennie", "wybrane_dni"):
            if (
                self.godzina is None
                or self.minuta is None
                or not (0 <= self.godzina <= 23)
                or not (0 <= self.minuta <= 59)
            ):
                raise BladPory(f"godzina poza zakresem: {self.godzina}:{self.minuta}")
            if self.tryb == "wybrane_dni" and not self.dni:
                raise BladPory("tryb wybrane_dni wymaga co najmniej jednego dnia")
            if any(d not in DZIEN_NA_CRON for d in self.dni):
                raise BladPory(f"nieprawidłowe dni: {self.dni!r}")
        elif self.tryb == "co_czas":
            if self.co is None or self.co < 1:
                raise BladPory(f"odstęp musi być dodatni: {self.co!r}")
            if self.jednostka not in ("min", "godz"):
                raise BladPory(f"nieznana jednostka czasu: {self.jednostka!r}")
        else:
            raise BladPory(f"nieznany tryb pory: {self.tryb!r}")

    @classmethod
    def codziennie(cls, godzina: int, minuta: int = 0) -> "Pora":
        return cls(tryb="codziennie", godzina=godzina, minuta=minuta)

    @classmethod
    def co_czas(cls, co: int, jednostka: JednostkaCzasu) -> "Pora":
        return cls(tryb="co_czas", co=co, jednostka=jednostka)

    @classmethod
    def w_dni(cls, dni: Sequence[str], godzina: int, minuta: int = 0) -> "Pora":
        return cls(tryb="wybrane_dni", godzina=godzina, minuta=minuta, dni=_normalizuj_dni(dni))

    @classmethod
    def z_slownika(cls, dane: Mapping[str, Any]) -> "Pora":
        """Buduje porę ze słownika z okna nowego automatu (dzien/co/dni lub pełne nazwy)."""
        tryb = str(dane.get("tryb", "")).strip()
        if tryb in ("dzien", "codziennie"):
            godzina, minuta = _parsuj_godzine(str(dane.get("godzina", "")))
            return cls.codziennie(godzina, minuta)
        if tryb in ("co", "co_czas"):
            co = dane.get("co")
            jednostka = str(dane.get("jednostka", "")).strip()
            if isinstance(co, bool) or not isinstance(co, int) or jednostka not in ("min", "godz"):
                raise BladPory(f"nieprawidłowe dane odstępu: {dane!r}")
            return cls.co_czas(co, jednostka)  # type: ignore[arg-type]
        if tryb in ("dni", "wybrane_dni"):
            dni_surowe = dane.get("dni")
            if not isinstance(dni_surowe, list) or not all(isinstance(d, str) for d in dni_surowe):
                raise BladPory(f"nieprawidłowa lista dni: {dni_surowe!r}")
            godzina, minuta = _parsuj_godzine(str(dane.get("godzina", "")))
            return cls.w_dni(dni_surowe, godzina, minuta)
        raise BladPory(f"nieznany tryb pory: {tryb!r}")

    @classmethod
    def z_opisu(cls, tekst: str) -> "Pora":
        """Odczytuje porę z opisu słownego (np. `codziennie o 07:00`, `co 15 min`, `w dni: ...`)."""
        czysty = " ".join(tekst.strip().split())
        if not czysty:
            raise BladPory("pusty opis pory")
        maly = czysty.lower()
        if maly in ("co minutę", "co minute"):
            return cls.co_czas(1, "min")
        if maly in ("co godzinę", "co godzine"):
            return cls.co_czas(1, "godz")
        if d := WZOR_CODZIENNIE.fullmatch(czysty):
            return cls.codziennie(int(d.group(1)), int(d.group(2)))
        if c := WZOR_CO_CZAS.fullmatch(czysty):
            jednostka: JednostkaCzasu = "min" if c.group(2).lower().startswith("min") else "godz"
            return cls.co_czas(int(c.group(1)), jednostka)
        if w := WZOR_WYBRANE_DNI.fullmatch(czysty):
            czesci = [s.strip() for s in w.group(1).split(",") if s.strip()]
            return cls.w_dni(czesci, int(w.group(2)), int(w.group(3)))
        raise BladPory(f"nierozpoznany opis pory: {tekst!r}")

    def slowami(self) -> str:
        """Czytelny opis po polsku zgodny z oknem nowego automatu."""
        if self.tryb == "codziennie":
            assert self.godzina is not None and self.minuta is not None
            return f"codziennie o {self.godzina:02d}:{self.minuta:02d}"
        if self.tryb == "co_czas":
            assert self.co is not None and self.jednostka is not None
            if self.jednostka == "min":
                return "co minutę" if self.co == 1 else f"co {self.co} min"
            return "co godzinę" if self.co == 1 else f"co {self.co} godz."
        assert self.godzina is not None and self.minuta is not None
        dni_tekst = ", ".join(DZIEN_ETYKIETA[d] for d in self.dni)
        return f"w dni: {dni_tekst} o {self.godzina:02d}:{self.minuta:02d}"

    def na_cron(self) -> str:
        """Przekład pory na 5-polowy wzór crona."""
        if self.tryb == "codziennie":
            assert self.godzina is not None and self.minuta is not None
            return f"{self.minuta} {self.godzina} * * *"
        if self.tryb == "co_czas":
            assert self.co is not None and self.jednostka is not None
            if self.jednostka == "min":
                if self.co == 1:
                    return "* * * * *"
                if self.co <= 59:
                    return f"*/{self.co} * * * *"
                if self.co % 60 == 0 and self.co // 60 <= 24:
                    return Pora.co_czas(self.co // 60, "godz").na_cron()
                raise BladPory(f"cron nie obsługuje odstępu co {self.co} min")
            if self.co == 1:
                return "0 * * * *"
            if self.co <= 23:
                return f"0 */{self.co} * * *"
            if self.co == 24:
                return "0 0 * * *"
            raise BladPory(f"cron nie obsługuje odstępu co {self.co} godz.")
        assert self.godzina is not None and self.minuta is not None
        dni_cron = ",".join(str(DZIEN_NA_CRON[d]) for d in self.dni)
        return f"{self.minuta} {self.godzina} * * {dni_cron}"

    def na_launchd(self) -> dict[str, Any]:
        """Przekład pory na klucz StartCalendarInterval albo StartInterval pliku plist."""
        if self.tryb == "codziennie":
            assert self.godzina is not None and self.minuta is not None
            return {"StartCalendarInterval": {"Hour": self.godzina, "Minute": self.minuta}}
        if self.tryb == "co_czas":
            assert self.co is not None and self.jednostka is not None
            mnoznik = 60 if self.jednostka == "min" else 3600
            return {"StartInterval": self.co * mnoznik}
        assert self.godzina is not None and self.minuta is not None
        reguly = [
            {"Weekday": DZIEN_NA_CRON[d], "Hour": self.godzina, "Minute": self.minuta}
            for d in self.dni
        ]
        return {"StartCalendarInterval": reguly[0] if len(reguly) == 1 else reguly}

    def na_schtasks(self) -> list[str]:
        """Przekład pory na argumenty /sc, /mo, /d, /st polecenia `schtasks /create`."""
        if self.tryb == "codziennie":
            assert self.godzina is not None and self.minuta is not None
            return ["/sc", "DAILY", "/st", f"{self.godzina:02d}:{self.minuta:02d}"]
        if self.tryb == "co_czas":
            assert self.co is not None and self.jednostka is not None
            if self.jednostka == "min":
                if self.co <= 1439:
                    return ["/sc", "MINUTE", "/mo", str(self.co)]
                if self.co == 1440:
                    return ["/sc", "DAILY", "/st", "00:00"]
                raise BladPory(f"schtasks nie obsługuje odstępu co {self.co} min")
            if self.co <= 23:
                return ["/sc", "HOURLY", "/mo", str(self.co)]
            if self.co == 24:
                return ["/sc", "DAILY", "/st", "00:00"]
            raise BladPory(f"schtasks nie obsługuje odstępu co {self.co} godz.")
        assert self.godzina is not None and self.minuta is not None
        dni_win = ",".join(DZIEN_NA_SCHTASKS[d] for d in self.dni)
        return ["/sc", "WEEKLY", "/d", dni_win, "/st", f"{self.godzina:02d}:{self.minuta:02d}"]
