"""Testy w przeglądarce: godziny panelu w strefie komputera, nie przeglądarki (wymagania: Czas)."""

from collections.abc import Iterator
from datetime import timedelta

import pytest

from pulsator import strefa
from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from pulsator.napisy import napisy
from tests.conftest import TERAZ
from tests.przegladarka import Otworz, automat, udawany_stan

WARSZAWA = "Europe/Warsaw"
WCZORAJ_0230 = (TERAZ - timedelta(days=1)).replace(hour=2, minute=30)
WCZORAJ_1430 = (TERAZ - timedelta(days=1)).replace(hour=14, minute=30)
JUTRO_0230 = (TERAZ + timedelta(days=1)).replace(hour=2, minute=30)


@pytest.fixture(autouse=True)
def komputer_w_utc(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(strefa, "strefa_komputera", lambda teraz: "Etc/UTC")
    yield


def _materialy() -> dict[str, object]:
    return automat(
        "m",
        "G",
        "dziala",
        kiedy="codziennie 02:30",
        ostatni={"t": WCZORAJ_0230.isoformat(), "wynik": "udany"},
        nastepny=JUTRO_0230.isoformat(),
        seria=[{"t": WCZORAJ_0230.isoformat(), "w": "udany", "s": 3}],
        bledy_lista=[WCZORAJ_1430.isoformat()],
    )


def test_godziny_wiersza_w_strefie_komputera(otworz: Otworz) -> None:
    """Harmonogram »codziennie 02:30« i przebieg z 02:30 UTC dają tę samą godzinę 02:30."""
    s = otworz(udawany_stan(_materialy()), strefa_przegladarki=WARSZAWA)
    assert s.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone") == WARSZAWA
    w = '.wiersz[data-id="m"]'
    assert "codziennie 02:30" in s.inner_text(f"{w} .k")
    assert "02:30" in s.inner_text(f"{w} .ostatni")
    assert "02:30" in s.inner_text(f"{w} .pierscien")
    assert "02:30" in (s.get_attribute(f"{w} .seria i.ok", "data-tip") or "")
    assert "03:30" not in s.inner_text("#grupy")
    s.click("#dzwonek")
    assert "14:30" in s.inner_text("#zdarzenia")
    assert "15:30" not in s.inner_text("#zdarzenia")


def test_os_doby_w_strefie_komputera(otworz: Otworz) -> None:
    """Napisy osi doby zaczynają się od pełnych kwadransów czasu komputera (TERAZ = 11:00 UTC)."""
    s = otworz(udawany_stan(_materialy()), strefa_przegladarki=WARSZAWA)
    os = s.inner_text("#doba .os")
    assert "11:00" in os and "12:00" not in os


def test_naglowek_podaje_strefe_komputera_i_czas_przegladarki(otworz: Otworz) -> None:
    s = otworz(udawany_stan(_materialy()), strefa_przegladarki=WARSZAWA)
    tekst = s.inner_text("#strefa-maszyny")
    assert napisy()["czas_komputera"].replace("{strefa}", "Etc/UTC") in tekst
    assert napisy()["u_ciebie_teraz"].split("{")[0] in tekst


def test_naglowek_bez_czasu_przegladarki_gdy_strefa_ta_sama(otworz: Otworz) -> None:
    s = otworz(udawany_stan(_materialy()), strefa_przegladarki="Etc/UTC")
    tekst = s.inner_text("#strefa-maszyny")
    assert napisy()["czas_komputera"].replace("{strefa}", "Etc/UTC") in tekst
    assert napisy()["u_ciebie_teraz"].split("{")[0] not in tekst


def test_okno_nowego_automatu_podaje_strefe_przy_porze(otworz: Otworz) -> None:
    """Pora wpisana w oknie liczy się w czasie komputera; napis mówi to przy polu pory."""
    s = otworz(udawany_stan(_materialy()), strefa_przegladarki=WARSZAWA)
    s.click("#nowy")
    s.wait_for_selector("#tlo-okna.otwarte #strefa-pory")
    tekst = s.inner_text("#strefa-pory")
    assert s.is_visible("#strefa-pory")
    assert napisy()["czas_komputera"].replace("{strefa}", "Etc/UTC") in tekst
    assert napisy()["u_ciebie_teraz"].split("{")[0] in tekst


def test_szuflada_w_strefie_komputera(otworz: Otworz, baza: Baza) -> None:
    baza.zapisz_automat(
        Automat(id="m", maszyna="m", zrodlo="cron", nazwa="materialy", polecenie="x", grupa="G")
    )
    baza.dodaj_przebieg(Przebieg(automat_id="m", start=WCZORAJ_0230, wynik="udany", czas_s=3.0))
    s = otworz(strefa_przegladarki=WARSZAWA)
    s.evaluate("window.otworzSzuflade('m')")
    s.wait_for_selector("#szuflada.otwarta")
    assert "02:30" in s.inner_text("#szuflada .lista-p")
    assert "02:30" in (s.text_content("#szuflada svg.wykres title") or "")
    assert "03:30" not in s.inner_text("#szuflada")
