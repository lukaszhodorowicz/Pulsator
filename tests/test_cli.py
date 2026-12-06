"""Testy punktu wejścia pulsator."""

import subprocess
import sys

import pytest

from pulsator import cli


def test_pomoc_dziala_jako_polecenie() -> None:
    wynik = subprocess.run(
        [sys.executable, "-m", "pulsator", "--help"], capture_output=True, text=True, check=False
    )
    assert wynik.returncode == 0
    assert "panel" in wynik.stdout
    assert "uruchom" in wynik.stdout


def test_uruchom_konczy_kodem_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["uruchom", "a1"]) == 2
    assert "nie zaimplementowane" in capsys.readouterr().err


def test_panel_uruchamia_serwer(monkeypatch: pytest.MonkeyPatch) -> None:
    wywolania: list[dict[str, object]] = []

    def udawany_serwer(aplikacja: object, **opcje: object) -> None:
        wywolania.append(opcje)

    monkeypatch.setattr(cli, "uruchom_serwer", udawany_serwer)
    monkeypatch.setattr(cli, "utworz_aplikacje", lambda: object())
    assert cli.main(["panel", "--port", "9999"]) == 0
    assert wywolania[0]["port"] == 9999
