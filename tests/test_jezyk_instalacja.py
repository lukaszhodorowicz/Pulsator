"""Testy języka przy instalacji: `zainstaluj --jezyk`, komputer zdalny dostaje język głównego."""

import json
from pathlib import Path

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.napisy.jezyk import zapisany_jezyk
from tests.test_instalacja import LINUX_OK, UdawanaUsluga
from tests.test_instalacja_zdalna import _cli_zdalny
from tests.test_komputer_dodaj import NOWY_COMMIT, Glowny, glowny  # noqa: F401
from tests.udawany_zdalny import przygotuj_zdalny


def test_zainstaluj_z_flaga_jezyk_zapisuje_jezyk(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza
) -> None:
    dane = _cli_zdalny(monkeypatch, tmp_path, baza, UdawanaUsluga(baza.sciezka, *LINUX_OK))
    assert cli.main(["zainstaluj", "--zdalny", "--jezyk", "en"]) == 0
    assert zapisany_jezyk(dane) == "en"
    assert cli.main(["zainstaluj", "--zdalny"]) == 0
    assert zapisany_jezyk(dane) == "en"  # powtórna instalacja bez flagi zostawia zapisany
    assert cli.main(["zainstaluj", "--zdalny", "--jezyk", "pl"]) == 0
    assert zapisany_jezyk(dane) == "pl"


def test_zainstaluj_pierwszy_raz_bez_flagi_zapisuje_jezyk_systemu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza
) -> None:
    dane = _cli_zdalny(monkeypatch, tmp_path, baza, UdawanaUsluga(baza.sciezka, *LINUX_OK))
    for nazwa in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(nazwa, raising=False)
    monkeypatch.setenv("LANG", "pl_PL.UTF-8")
    assert cli.main(["zainstaluj", "--zdalny"]) == 0
    assert zapisany_jezyk(dane) == "pl"


def test_zainstaluj_odrzuca_nieznany_jezyk() -> None:
    with pytest.raises(SystemExit):
        cli.main(["zainstaluj", "--jezyk", "de"])


def _wywolania_instalacji(g: Glowny) -> list[str]:
    linie = g.ssh.plik_logu.read_text(encoding="utf-8").splitlines()
    polecenia = [str(json.loads(linia)["polecenie"]) for linia in linie]
    return [p for p in polecenia if "zainstaluj" in p]


@pytest.mark.parametrize("jezyk", ["en", "pl"])
def test_komputer_dodaj_przekazuje_jezyk_glownego(glowny: Glowny, jezyk: str) -> None:  # noqa: F811
    """S38: `komputer dodaj` woła tam `zainstaluj --zdalny --jezyk <język tutaj>`."""
    glowny.monkeypatch.setenv("PULSATOR_LANG", jezyk)
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    kod, _, blad = glowny.komputer("dodaj", "vps")
    assert kod == 0, blad
    (instalacja,) = _wywolania_instalacji(glowny)
    assert f"zainstaluj --zdalny --jezyk {jezyk}" in instalacja
    assert zapisany_jezyk(zdalny.dane / "pulsator") == jezyk


def test_komputer_zaktualizuj_przekazuje_jezyk_glownego(glowny: Glowny) -> None:  # noqa: F811
    przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps")[0] == 0
    glowny.monkeypatch.setenv("PULSATOR_LANG", "en")
    glowny.ustaw_commit(NOWY_COMMIT)
    kod, _, blad = glowny.komputer("zaktualizuj", "vps")
    assert kod == 0, blad
    assert "--jezyk en" in _wywolania_instalacji(glowny)[-1]
