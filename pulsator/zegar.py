"""Jedyne źródło bieżącego czasu w Pulsatorze; w testach podmieniane stałym zegarem."""

from datetime import UTC, datetime
from typing import Protocol


class Zegar(Protocol):
    def teraz(self) -> datetime: ...


class SystemowyZegar:
    def teraz(self) -> datetime:
        return datetime.now(UTC)


class StalyZegar:
    def __init__(self, chwila: datetime) -> None:
        self.chwila = chwila

    def teraz(self) -> datetime:
        return self.chwila
