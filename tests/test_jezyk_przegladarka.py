"""Testy języka panelu w przeglądarce: LANG=en daje angielski panel, przełącznik w stopce."""

import re
from pathlib import Path

import pytest

from pulsator.baza import Baza
from pulsator.napisy.jezyk import zapisany_jezyk
from tests.przegladarka import Otworz, dodaj
from tests.test_jezyk import ustaw_system

POLSKIE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")


@pytest.fixture
def baza_po_angielsku(baza: Baza) -> Baza:
    """Przykładowe automaty z angielskimi nazwami i grupami."""
    dodaj(baza, "a1", "Mail", ["udany", "udany"], nazwa="Inbox digest")
    dodaj(baza, "a2", "Backups", ["udany", "blad"], nazwa="Nightly backup")
    dodaj(baza, "a3", "Mail", ["ruszyl"], nazwa="Newsletter check")
    dodaj(baza, "a4", "Other", [], nazwa="Report", harmonogram_slowami="every 15 min")
    return baza


def test_lang_en_bez_pulsator_lang_daje_panel_po_angielsku(
    otworz: Otworz, baza_po_angielsku: Baza, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S8: LANG=en_US.UTF-8 bez PULSATOR_LANG daje panel po angielsku, bez polskich znaków."""
    ustaw_system(monkeypatch, tmp_path, "en_US.UTF-8")
    s = otworz()
    assert s.get_attribute("html", "lang") == "en"
    kafle = s.inner_text("#kafle")
    assert all(slowo in kafle for slowo in ("OK", "Failed", "Late", "No result"))
    assert "Last 24 hours and next 12 hours" in (s.text_content(".karta h2") or "")
    os_doby = s.text_content("#doba .godziny .os") or ""
    assert "now" in os_doby and "AM" not in os_doby and "PM" not in os_doby
    widoczny = s.inner_text("body")
    assert POLSKIE.findall(widoczny) == [], widoczny


def test_lang_pl_daje_dzisiejszy_panel(
    otworz: Otworz, baza_po_angielsku: Baza, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S8: LANG=pl_PL.UTF-8 daje panel po polsku jak dotąd."""
    ustaw_system(monkeypatch, tmp_path, "pl_PL.UTF-8")
    s = otworz()
    assert s.get_attribute("html", "lang") == "pl"
    assert "padło" in s.inner_text("#kafle")
    assert "Ostatnia doba i najbliższe 12 godzin" in (s.text_content(".karta h2") or "")
    assert "teraz" in (s.text_content("#doba .godziny .os") or "")


def test_przelacznik_w_stopce_zmienia_jezyk_i_zostaje_po_przeladowaniu(
    otworz: Otworz, baza_po_angielsku: Baza, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S8: przełącznik »English · Polski« w stopce zapisuje język, zostaje po przeładowaniu."""
    dane = ustaw_system(monkeypatch, tmp_path, "pl_PL.UTF-8")
    s = otworz()
    stopka = s.inner_text("#przelacznik-jezyka")
    assert "English" in stopka and "Polski" in stopka
    assert s.get_attribute('[data-jezyk="pl"]', "aria-pressed") == "true"
    s.click('[data-jezyk="en"]')
    s.wait_for_function("document.documentElement.lang === 'en'")
    s.wait_for_selector("#kafle .kafel")
    assert "Failed" in s.inner_text("#kafle")
    assert zapisany_jezyk(dane) == "en"
    s.reload()
    s.wait_for_selector("#kafle .kafel")
    assert s.get_attribute("html", "lang") == "en"
    assert s.get_attribute('[data-jezyk="en"]', "aria-pressed") == "true"
    s.click('[data-jezyk="pl"]')
    s.wait_for_function("document.documentElement.lang === 'pl'")
    s.wait_for_selector("#kafle .kafel")
    assert "padło" in s.inner_text("#kafle")
