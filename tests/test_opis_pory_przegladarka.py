"""Test przeglądarki: opis pory pod nazwą automatu w języku panelu, zmiana w stopce (S8)."""

import pytest

from pulsator.baza import Baza
from pulsator.model import Automat
from tests.przegladarka import Otworz, Strona, dodaj

ZAKAZANE = ("co ", "codziennie", "pn", "godz.")


def _opisy(s: Strona) -> list[str]:
    return s.eval_on_selector_all(".nazwa-a .k", "w => w.map(x => x.textContent)")


def test_S8_opis_pory_po_angielsku_i_po_polsku_po_przelaczeniu(
    otworz: Otworz, baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PULSATOR_LANG=en: opisy pory bez polskich słów; »Polski« w stopce przywraca »co 15 min«."""
    dodaj(baza, "cron", "Poczta", [], harmonogram_slowami="co 15 min")
    dodaj(baza, "kopia", "Kopie", [], harmonogram_slowami="codziennie 03:00")
    dodaj(baza, "raport", "Raporty", [], harmonogram_slowami="pn 07:00")
    dodaj(baza, "minuta", "Inne", [], harmonogram_slowami="co minutę")
    dodaj(baza, "dwie", "Inne", [], harmonogram_slowami="co 2 godz., przy logowaniu")
    baza.zapisz_automat(
        Automat(
            id="harmonogram:\\Raport",
            maszyna="m",
            zrodlo="harmonogram",
            nazwa="\\Raport",
            polecenie="C:\\r.bat",
            harmonogram_slowami="Codziennie 08:00:00",
        )
    )
    monkeypatch.setenv("PULSATOR_LANG", "en")
    s = otworz()
    opisy = _opisy(s)
    for oczekiwany in ("every 15 min", "daily 03:00", "Mon 07:00", "every minute", "Daily"):
        assert any(o.startswith(oczekiwany) for o in opisy), opisy
    assert "every 2 h, at login" in opisy
    for opis in opisy:
        assert not any(slowo in opis for slowo in ZAKAZANE), opis

    # Przełącznik w stopce zapisuje język; PULSATOR_LANG ma pierwszeństwo, więc go zdejmuję.
    monkeypatch.delenv("PULSATOR_LANG")
    s.click('[data-jezyk="pl"]')
    s.wait_for_function("document.documentElement.lang === 'pl'")
    s.wait_for_selector("#kafle .kafel")
    opisy = _opisy(s)
    assert "co 15 min" in opisy
    assert {"codziennie 03:00", "pn 07:00", "co minutę", "Codziennie 08:00:00"} <= set(opisy)
