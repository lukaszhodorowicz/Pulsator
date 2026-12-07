"""Model danych Pulsatora: automat, przebieg i stany automatu."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, get_args

Zrodlo = Literal["cron", "systemd", "launchd", "harmonogram", "pulsator"]
Rodzaj = Literal["porowy", "ciagly"]
Wynik = Literal["udany", "blad", "ruszyl", "zablokowany", "pominiety"]
Pochodzenie = Literal["zrodlo", "nakladka"]
Stan = Literal["dziala", "padlo", "spozniony", "bez_wyniku", "czeka", "chodzi", "stoi"]

STANY: tuple[Stan, ...] = get_args(Stan)


@dataclass
class Automat:
    id: str
    maszyna: str
    zrodlo: Zrodlo
    nazwa: str
    polecenie: str
    harmonogram_slowami: str = ""
    rodzaj: Rodzaj = "porowy"
    grupa: str = "Inne"
    grupa_uzytkownika: bool = False
    schowany: bool = False
    wstrzymany: bool = False
    sledzony: bool = False
    poziom_zgody: str = "auto"
    skill: str | None = None
    co_ma_zrobic: str | None = None
    opis: str = ""


@dataclass
class Przebieg:
    automat_id: str
    start: datetime
    wynik: Wynik
    koniec: datetime | None = None
    kod: int | None = None
    czas_s: float | None = None
    powod: str | None = None
    koniec_wydruku: str | None = None
    pochodzenie: Pochodzenie = "zrodlo"


@dataclass(frozen=True)
class StanUslugi:
    """Stan usługi bez pory: chodzi albo stoi, od kiedy i ile razy się restartowała."""

    stan: Literal["chodzi", "stoi"]
    od: datetime | None
    restarty: int

    @property
    def kafel(self) -> Literal["dziala", "padlo"]:
        """Stojąca usługa liczy się w panelu jako padła (S14)."""
        return "dziala" if self.stan == "chodzi" else "padlo"
