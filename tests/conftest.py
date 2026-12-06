"""Wspólne przygotowanie testów: baza w katalogu tymczasowym i stały zegar."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from pulsator.baza import Baza

TERAZ = datetime(2026, 12, 6, 11, 0, tzinfo=UTC)


@pytest.fixture
def baza(tmp_path: Path) -> Iterator[Baza]:
    b = Baza(tmp_path / "pulsator.sqlite")
    yield b
    b.zamknij()


from tests.przegladarka import baza_z_automatami, otworz, przegladarka  # noqa: E402, F401
