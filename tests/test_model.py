"""Testy dymne modelu danych."""

from pulsator.model import STANY, Automat


def test_automat_ma_domyslne_pola() -> None:
    a = Automat(id="a1", maszyna="m", zrodlo="pulsator", nazwa="n", polecenie="p")
    assert a.rodzaj == "porowy"
    assert a.poziom_zgody == "auto"
    assert not a.schowany and not a.wstrzymany and not a.sledzony


def test_stany() -> None:
    assert set(STANY) == {"dziala", "padlo", "spozniony", "bez_wyniku", "czeka", "chodzi", "stoi"}
