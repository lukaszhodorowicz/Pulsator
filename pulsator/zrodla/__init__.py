"""Interfejs źródła automatów (cron, systemd, launchd, harmonogram) i udawane źródło do testów."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable

from pulsator.model import Automat, Przebieg, StanUslugi


class ZrodloAutomatow(Protocol):
    def automaty(self) -> list[Automat]: ...
    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]: ...
    def nastepny(self, automat: Automat) -> datetime | None: ...
    def dostepne(self) -> bool: ...


@runtime_checkable
class ZrodloTerminow(Protocol):
    """Źródło, które potrafi wyliczyć listę terminów automatu w oknie czasu."""

    def terminy(self, automat: Automat, od: datetime, do: datetime) -> list[datetime]: ...


@runtime_checkable
class ZrodloOdczytu(Protocol):
    """Źródło, które samo wie, na jaką chwilę zna starty (ostatni udany odczyt dziennika)."""

    def chwila_odczytu(self) -> datetime | None: ...


@runtime_checkable
class ZrodloUslug(Protocol):
    """Źródło, które zna stan usług bez pory (chodzi albo stoi)."""

    def stan_uslugi(self, automat: Automat) -> StanUslugi | None: ...


@dataclass
class UdawaneZrodlo:
    lista: list[Automat] = field(default_factory=list)
    lista_przebiegow: dict[str, list[Przebieg]] = field(default_factory=dict)
    nastepne: dict[str, datetime] = field(default_factory=dict)
    czy_dostepne: bool = True
    lista_terminow: dict[str, list[datetime]] = field(default_factory=dict)
    stany_uslug: dict[str, StanUslugi] = field(default_factory=dict)
    zapytania: list[tuple[str, datetime]] = field(default_factory=list)

    def automaty(self) -> list[Automat]:
        return list(self.lista)

    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]:
        self.zapytania.append((automat.id, od))
        return [p for p in self.lista_przebiegow.get(automat.id, []) if p.start >= od]

    def nastepny(self, automat: Automat) -> datetime | None:
        return self.nastepne.get(automat.id)

    def terminy(self, automat: Automat, od: datetime, do: datetime) -> list[datetime]:
        """Terminy z listy; bez listy sam następny termin, gdy wypada w oknie."""
        lista = self.lista_terminow.get(automat.id)
        if lista is None:
            n = self.nastepne.get(automat.id)
            lista = [n] if n else []
        return [t for t in lista if od <= t < do]

    def stan_uslugi(self, automat: Automat) -> StanUslugi | None:
        return self.stany_uslug.get(automat.id)

    def dostepne(self) -> bool:
        return self.czy_dostepne
