"""Odczyt napisów panelu z pulsator/napisy/pl.json i słownika grup z grupy-pl.json."""

import json
from functools import cache
from pathlib import Path


@cache
def napisy() -> dict[str, str]:
    return json.loads((Path(__file__).parent / "pl.json").read_text(encoding="utf-8"))


@cache
def slownik_grup() -> tuple[str, dict[str, list[str]]]:
    dane = json.loads((Path(__file__).parent / "grupy-pl.json").read_text(encoding="utf-8"))
    return str(dane["domyslna"]), {str(k): [str(s) for s in v] for k, v in dane["grupy"].items()}
