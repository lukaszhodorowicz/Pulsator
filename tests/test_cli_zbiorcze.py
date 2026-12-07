"""Testy polecenia `pulsator akcja-wszystkie sledz --json`, które panel woła przez SSH (S45)."""

import io
import json

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ
from tests.test_sledzenie import PROGRAM
from tests.test_sledzenie_zbiorcze import przygotuj, sledzone, zapisy


def test_S45_cli_akcja_wszystkie_podglad_i_zmiana_z_id_ze_stdin(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    """S45: `pulsator akcja-wszystkie sledz --json` bierze listę id ze stdin i drukuje JSON."""
    polecenia, zwykle, wstrzymany = przygotuj(baza)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "zegar_systemu", lambda: StalyZegar(TERAZ))
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "sciezka_pulsatora", lambda: PROGRAM)

    def wejscie(tekst: str) -> None:
        monkeypatch.setattr("sys.stdin", io.StringIO(tekst))

    assert cli.main(["akcja-wszystkie", "sledz", "--podglad", "--json"]) == 0
    podglad = json.loads(capsys.readouterr().out)
    assert {p["id"] for p in podglad["do_przepiecia"]} == {*zwykle, wstrzymany}
    assert zapisy(polecenia) == 0

    wejscie(json.dumps({"id": zwykle[:2]}))
    assert cli.main(["akcja-wszystkie", "sledz", "--json"]) == 0
    wynik = json.loads(capsys.readouterr().out)
    assert [p["id"] for p in wynik["sledzone"]] == zwykle[:2]
    assert zapisy(polecenia) == 1 and sledzone(baza) == {*zwykle[:2], "cron:faktury"}

    for zle in ("to nie json", json.dumps({"id": []})):
        wejscie(zle)
        assert cli.main(["akcja-wszystkie", "sledz", "--json"]) == 1
        assert json.loads(capsys.readouterr().out) == {"blad": napisy()["nieprawidlowe_dane"]}
    assert cli.main(["akcja-wszystkie", "wstrzymaj", "--podglad"]) == 1
    assert json.loads(capsys.readouterr().out) == {"blad": napisy()["nieznana_akcja"]}
    assert zapisy(polecenia) == 1
