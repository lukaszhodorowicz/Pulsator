"""Testy stanów automatu, granicy spóźnienia, kubełków osi doby i liczb z 7 dni w stanie panelu."""

from datetime import timedelta
from typing import Any

import pytest

from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg, StanUslugi, Wynik
from pulsator.widok import NAPRZOD, WSTECZ, stan_panelu
from tests.conftest import TERAZ

MIN = timedelta(minutes=1)


def dodaj(baza: Baza, id_: str = "a1", **pola: Any) -> None:
    baza.zapisz_automat(
        Automat(id=id_, maszyna="m", zrodlo="cron", nazwa=id_, polecenie="p", **pola)
    )


def przebieg(baza: Baza, start_min: float, wynik: Wynik, **pola: Any) -> None:
    baza.dodaj_przebieg(Przebieg("a1", TERAZ + start_min * MIN, wynik, **pola))


def jeden(baza: Baza) -> dict[str, Any]:
    (a,) = stan_panelu(baza, TERAZ)["automaty"]
    return a


def test_brak_przebiegow_to_czeka(baza: Baza) -> None:
    dodaj(baza)
    assert jeden(baza)["stan"] == "czeka"


@pytest.mark.parametrize(
    ("wynik", "stan"),
    [("udany", "dziala"), ("blad", "padlo"), ("zablokowany", "padlo"), ("ruszyl", "bez_wyniku")],
)
def test_stan_z_ostatniego_przebiegu_S1(baza: Baza, wynik: Wynik, stan: str) -> None:
    """S1: kafle liczą stan z wyniku ostatniego przebiegu."""
    dodaj(baza)
    przebieg(baza, -60, "blad" if wynik == "udany" else "udany")
    przebieg(baza, -5, wynik)
    a = jeden(baza)
    assert a["stan"] == stan and a["kafel"] == stan


@pytest.mark.parametrize(("pora_min", "spozniony"), [(-2, False), (-2.02, True), (-30, True)])
def test_granica_spoznienia_S18(baza: Baza, pora_min: float, spozniony: bool) -> None:
    """S18: spóźniony dopiero, gdy od pory minęło ponad 2 minuty bez startu."""
    dodaj(baza)
    przebieg(baza, -60, "udany")
    baza.zapisz_terminy("a1", [TERAZ + pora_min * MIN], TERAZ - timedelta(hours=2))
    assert (jeden(baza)["stan"] == "spozniony") is spozniony


def test_start_po_porze_to_nie_spoznienie_S18(baza: Baza) -> None:
    dodaj(baza)
    baza.zapisz_terminy("a1", [TERAZ - 30 * MIN], TERAZ - timedelta(hours=2))
    przebieg(baza, -30 + 1 / 60, "udany")
    assert jeden(baza)["stan"] == "dziala"


def test_wstrzymany_nie_jest_spozniony_S18(baza: Baza) -> None:
    dodaj(baza, wstrzymany=True)
    przebieg(baza, -60, "udany")
    baza.zapisz_terminy("a1", [TERAZ - 30 * MIN], TERAZ - timedelta(hours=2))
    assert jeden(baza)["stan"] == "dziala"


def test_usluga_chodzi_od_kiedy_S13(baza: Baza) -> None:
    """S13: usługa bez pory, która chodzi, ma stan »chodzi« i od kiedy."""
    dodaj(baza, rodzaj="ciagly")
    od = TERAZ - timedelta(hours=5)
    baza.zapisz_stan_uslugi("a1", StanUslugi("chodzi", od, 3))
    a = jeden(baza)
    assert (a["stan"], a["kafel"]) == ("chodzi", "dziala")
    assert a["usluga"] == {"od": od.isoformat(), "restarty": 3}


def test_usluga_stoi_liczy_sie_jako_padla_S14(baza: Baza) -> None:
    """S14: stojąca usługa bez pory liczy się do kafla »padło«."""
    dodaj(baza, rodzaj="ciagly")
    baza.zapisz_stan_uslugi("a1", StanUslugi("stoi", None, 0))
    a = jeden(baza)
    assert (a["stan"], a["kafel"]) == ("stoi", "padlo")


def test_kubelki_osi_doby_S6(baza: Baza) -> None:
    """S6: oś doby ma 96 kubełków po 15 min wstecz: [udane, błędy, ruszył, pominięte]."""
    dodaj(baza)
    przebieg(baza, -24 * 60 - 1 / 60, "udany")  # przed osią
    przebieg(baza, -24 * 60, "udany")  # pierwszy kubełek
    przebieg(baza, -15, "blad")  # kubełek 95 od początku
    przebieg(baza, -0.01, "zablokowany")
    przebieg(baza, -15.01, "ruszyl")  # kubełek 94
    przebieg(baza, -30.01, "pominiety")  # kubełek 93
    os = jeden(baza)["os"]
    assert len(os) == WSTECZ
    assert os[0] == [1, 0, 0, 0]
    assert os[93] == [0, 0, 0, 1]
    assert os[94] == [0, 0, 1, 0]
    assert os[95] == [0, 2, 0, 0]
    assert sum(sum(k) for k in os) == 5


def test_kubelki_przyszle_S6(baza: Baza) -> None:
    """S6: 48 kubełków naprzód z liczbą zaplanowanych przebiegów i najbliższy termin (S5)."""
    dodaj(baza)
    terminy = [TERAZ - MIN, TERAZ, TERAZ + 5 * MIN, TERAZ + 15 * MIN, TERAZ + 12 * 60 * MIN]
    baza.zapisz_terminy("a1", [*terminy, TERAZ + (12 * 60 - 0.5) * MIN], TERAZ - MIN)
    a = jeden(baza)
    assert len(a["przyszle"]) == NAPRZOD
    assert a["przyszle"][:2] == [2, 1]
    assert a["przyszle"][47] == 1
    assert sum(a["przyszle"]) == 4
    assert a["nastepny"] == TERAZ.isoformat()


def test_seria_30_ostatnich_przebiegow_S3(baza: Baza) -> None:
    """S3: słupki to 30 ostatnich przebiegów z wynikiem i czasem trwania."""
    dodaj(baza)
    for i in range(35):
        przebieg(baza, -60 * (35 - i), "udany", czas_s=float(i))
    seria = jeden(baza)["seria"]
    assert len(seria) == 30
    assert seria[-1] == {"t": (TERAZ - 60 * MIN).isoformat(), "w": "udany", "s": 34.0}


def test_liczby_z_7_dni_i_lista_bledow(baza: Baza) -> None:
    dodaj(baza)
    przebieg(baza, -8 * 24 * 60, "blad")  # poza tygodniem
    przebieg(baza, -60, "udany", czas_s=10.0)
    przebieg(baza, -50, "udany", czas_s=20.0)
    przebieg(baza, -40, "blad", powod="x")
    przebieg(baza, -30, "zablokowany")
    przebieg(baza, -20, "ruszyl")
    a = jeden(baza)
    assert (a["ok7"], a["bledy7"], a["razem7"]) == (2, 2, 5)
    assert a["sredni_s"] == 15.0
    assert a["bledy_lista"] == [(TERAZ - 40 * MIN).isoformat(), (TERAZ - 30 * MIN).isoformat()]
    assert a["ostatni"] == {"t": (TERAZ - 20 * MIN).isoformat(), "wynik": "ruszyl"}


def test_pominiety_nie_liczy_sie_do_bledow_stanu_ani_zdarzen_S1_S3_S6(baza: Baza) -> None:
    """S1, S3, S6: udany, pominięty, udany daje stan »działa«, 0 błędów, puste Zdarzenia i 100%."""
    dodaj(baza)
    przebieg(baza, -60, "udany", czas_s=10.0)
    przebieg(baza, -30, "pominiety", czas_s=0.0, powod="pominięty, poprzedni trwa")
    przebieg(baza, -10, "udany", czas_s=20.0)
    a = jeden(baza)
    assert (a["stan"], a["kafel"]) == ("dziala", "dziala")
    assert (a["ok7"], a["bledy7"], a["razem7"]) == (2, 0, 3)
    assert a["sredni_s"] == 15.0
    assert a["bledy_lista"] == []
    assert [p["w"] for p in a["seria"]] == ["udany", "pominiety", "udany"]
    assert a["os"][94] == [0, 0, 0, 1]


@pytest.mark.parametrize(
    ("wczesniejszy", "stan", "kafel"),
    [("udany", "dziala", "dziala"), ("blad", "padlo", "padlo"), (None, "czeka", "czeka")],
)
def test_ostatni_pominiety_nie_daje_padlo_S1(
    baza: Baza, wczesniejszy: Wynik | None, stan: str, kafel: str
) -> None:
    """S1: pominięty na końcu historii nie zmienia stanu w »padło«."""
    dodaj(baza)
    if wczesniejszy is not None:
        przebieg(baza, -30, wczesniejszy)
    przebieg(baza, -10, "pominiety", czas_s=0.0, powod="pominięty, poprzedni trwa")
    a = jeden(baza)
    assert (a["stan"], a["kafel"]) == (stan, kafel)
    assert a["bledy_lista"] == ([(TERAZ - 30 * MIN).isoformat()] if wczesniejszy == "blad" else [])
