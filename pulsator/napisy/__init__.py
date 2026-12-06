"""Odczyt napisów panelu z pulsator/napisy/pl.json."""

import json
from functools import cache
from pathlib import Path


@cache
def napisy() -> dict[str, str]:
    return json.loads((Path(__file__).parent / "pl.json").read_text(encoding="utf-8"))
