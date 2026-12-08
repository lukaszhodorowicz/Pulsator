"""Udawany stan zrzutu ikon stanów ma opis pory w języku zrzutu (Pulsator-59)."""

import pytest

from pulsator.napisy.jezyk import ZMIENNA
from skrypty.zrzut_ikon_stanow import stan_zrzutu


def _opisy() -> list[str]:
    return [a["kiedy"] for a in stan_zrzutu()["automaty"]]


def test_zrzut_po_angielsku_bez_polskiego_opisu_pory(monkeypatch: pytest.MonkeyPatch) -> None:
    """--jezyk en: pod żadnym automatem nie ma »co «, tylko »every 15 min«."""
    monkeypatch.setenv(ZMIENNA, "en")
    opisy = _opisy()
    assert opisy and all(o == "every 15 min" for o in opisy)
    assert not any("co " in o for o in opisy)


def test_zrzut_po_polsku_zostawia_co_15_min(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ZMIENNA, "pl")
    assert set(_opisy()) == {"co 15 min"}
