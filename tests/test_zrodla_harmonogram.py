"""Testy dymne interfejsów źródeł automatów i harmonogramu."""

from datetime import timedelta

from pulsator.harmonogram import Harmonogram, UdawanyHarmonogram
from pulsator.model import Automat, Przebieg
from pulsator.zrodla import UdawaneZrodlo, ZrodloAutomatow
from tests.conftest import TERAZ

A = Automat(id="a1", maszyna="m", zrodlo="cron", nazwa="n", polecenie="p")


def test_udawane_zrodlo() -> None:
    p = Przebieg(automat_id="a1", start=TERAZ, wynik="ruszyl")
    z: ZrodloAutomatow = UdawaneZrodlo([A], {"a1": [p]}, {"a1": TERAZ + timedelta(hours=1)})
    assert z.dostepne()
    assert z.automaty() == [A]
    assert z.przebiegi(A, TERAZ - timedelta(days=1)) == [p]
    assert z.przebiegi(A, TERAZ + timedelta(minutes=1)) == []
    assert z.nastepny(A) == TERAZ + timedelta(hours=1)


def test_udawany_harmonogram() -> None:
    h: Harmonogram = UdawanyHarmonogram()
    h.zapisz(A)
    h.wstrzymaj(A.id)
    h.wznow(A.id)
    h.uruchom_teraz(A.id)
    h.usun(A.id)
    assert isinstance(h, UdawanyHarmonogram)
    assert [c for c, _ in h.wywolania] == ["zapisz", "wstrzymaj", "wznow", "uruchom_teraz", "usun"]
