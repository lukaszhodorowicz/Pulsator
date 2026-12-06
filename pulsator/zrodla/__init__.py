"""Interfejs źródła automatów (cron, systemd, launchd, harmonogram) i udawane źródło do testów."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from pulsator.model import Automat, Przebieg


class ZrodloAutomatow(Protocol):
    def automaty(self) -> list[Automat]: ...
    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]: ...
    def nastepny(self, automat: Automat) -> datetime | None: ...
    def dostepne(self) -> bool: ...


@dataclass
class UdawaneZrodlo:
    lista: list[Automat] = field(default_factory=list)
    lista_przebiegow: dict[str, list[Przebieg]] = field(default_factory=dict)
    nastepne: dict[str, datetime] = field(default_factory=dict)
    czy_dostepne: bool = True

    def automaty(self) -> list[Automat]:
        return list(self.lista)

    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]:
        return [p for p in self.lista_przebiegow.get(automat.id, []) if p.start >= od]

    def nastepny(self, automat: Automat) -> datetime | None:
        return self.nastepne.get(automat.id)

    def dostepne(self) -> bool:
        return self.czy_dostepne
