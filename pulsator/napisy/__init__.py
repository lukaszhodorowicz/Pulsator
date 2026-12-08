"""Napisy panelu (pl.json, en.json) i słownik grup (grupy-pl.json, grupy-en.json) w języku."""

import json
from functools import cache
from pathlib import Path

from pulsator.napisy.jezyk import biezacy_jezyk

KATALOG = Path(__file__).parent


@cache
def _napisy_jezyka(jezyk: str) -> dict[str, str]:
    return json.loads((KATALOG / f"{jezyk}.json").read_text(encoding="utf-8"))


@cache
def _slownik_jezyka(jezyk: str) -> tuple[str, dict[str, list[str]]]:
    dane = json.loads((KATALOG / f"grupy-{jezyk}.json").read_text(encoding="utf-8"))
    return str(dane["domyslna"]), {str(k): [str(s) for s in v] for k, v in dane["grupy"].items()}


def napisy(jezyk: str | None = None) -> dict[str, str]:
    """Napisy podanego języka, a bez niego bieżącego (zmiana języka działa bez restartu)."""
    return _napisy_jezyka(jezyk or biezacy_jezyk())


def slownik_grup(jezyk: str | None = None) -> tuple[str, dict[str, list[str]]]:
    """Grupa domyślna i słowa kluczowe grup w podanym albo bieżącym języku."""
    return _slownik_jezyka(jezyk or biezacy_jezyk())
