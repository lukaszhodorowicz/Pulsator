"""Interfejs harmonogramu automatów zakładanych przez Pulsator i udawana wersja do testów."""

from dataclasses import dataclass, field
from typing import Protocol

from pulsator.model import Automat


class Harmonogram(Protocol):
    def zapisz(self, automat: Automat) -> None: ...
    def usun(self, automat_id: str) -> None: ...
    def wstrzymaj(self, automat_id: str) -> None: ...
    def wznow(self, automat_id: str) -> None: ...
    def uruchom_teraz(self, automat_id: str) -> None: ...


@dataclass
class UdawanyHarmonogram:
    """Zapisuje wywołania zamiast zmieniać system."""

    wywolania: list[tuple[str, str]] = field(default_factory=list)

    def zapisz(self, automat: Automat) -> None:
        self.wywolania.append(("zapisz", automat.id))

    def usun(self, automat_id: str) -> None:
        self.wywolania.append(("usun", automat_id))

    def wstrzymaj(self, automat_id: str) -> None:
        self.wywolania.append(("wstrzymaj", automat_id))

    def wznow(self, automat_id: str) -> None:
        self.wywolania.append(("wznow", automat_id))

    def uruchom_teraz(self, automat_id: str) -> None:
        self.wywolania.append(("uruchom_teraz", automat_id))
