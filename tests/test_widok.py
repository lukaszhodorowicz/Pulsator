"""Testy stanu panelu w kształcie stałej D ze szkicu."""

from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from pulsator.widok import stan_panelu
from tests.conftest import TERAZ


def test_pusta_baza_daje_pusta_liste(baza: Baza) -> None:
    stan = stan_panelu(baza, TERAZ)
    assert stan["automaty"] == []
    assert stan["teraz"] == TERAZ.isoformat()
    assert {"maszyna", "system", "skille", "kubel_min", "wstecz", "naprzod"} <= stan.keys()


def test_automat_ma_pola_szkicu(baza: Baza) -> None:
    baza.zapisz_automat(
        Automat(id="a1", maszyna="m", zrodlo="cron", nazwa="Kopia", polecenie="x", grupa="G")
    )
    baza.dodaj_przebieg(Przebieg(automat_id="a1", start=TERAZ, wynik="udany", kod=0))
    (a,) = stan_panelu(baza, TERAZ)["automaty"]
    assert a["nazwa"] == "Kopia" and a["grupa"] == "G"
    assert a["poziom_zgody"] == "auto" and a["rodzaj"] == "porowy"
    assert a["ostatni"] == {"t": TERAZ.isoformat(), "wynik": "udany"}


def test_schowany_automat_nie_trafia_do_listy(baza: Baza) -> None:
    baza.zapisz_automat(
        Automat(id="a1", maszyna="m", zrodlo="cron", nazwa="n", polecenie="x", schowany=True)
    )
    assert stan_panelu(baza, TERAZ)["automaty"] == []
