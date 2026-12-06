"""Testy punktu wejścia pulsator."""

import subprocess
import sys

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.nakladka import KLUCZ_LIMITU, limit_s
from pulsator.system import UdawanePolecenia, WynikPolecenia


def test_pomoc_dziala_jako_polecenie() -> None:
    wynik = subprocess.run(
        [sys.executable, "-m", "pulsator", "--help"], capture_output=True, text=True, check=False
    )
    assert wynik.returncode == 0
    assert "panel" in wynik.stdout
    assert "uruchom" in wynik.stdout


def _nakladka(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, kod: int
) -> tuple[UdawanePolecenia, Baza]:
    baza.zapisz_automat(Automat("a1", "m", "cron", "kopia", "kopia.sh"))
    polecenia = UdawanePolecenia({("sh", "-c", "kopia.sh"): WynikPolecenia(kod, "", "")})
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr("pulsator.nakladka.polecenie_powloki", lambda t: ["sh", "-c", t])
    return polecenia, baza


def test_uruchom_zapisuje_przebieg(monkeypatch: pytest.MonkeyPatch, baza: Baza) -> None:
    polecenia, _ = _nakladka(monkeypatch, baza, 0)
    assert cli.main(["uruchom", "a1", "--limit-min", "5"]) == 0
    assert polecenia.limity == [300.0]
    assert [p.wynik for p in baza.przebiegi("a1")] == ["udany"]


def test_uruchom_z_bledem_konczy_kodem_1(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    polecenia, _ = _nakladka(monkeypatch, baza, 4)
    assert cli.main(["uruchom", "a1"]) == 1
    assert polecenia.limity == [3600.0], "domyślny limit 60 minut"
    assert "kod wyjścia 4" in capsys.readouterr().err


def test_limit_z_ustawien(baza: Baza) -> None:
    with baza.polaczenie:
        baza.polaczenie.execute(
            "INSERT INTO ustawienia (klucz, wartosc) VALUES (?, '15')", (KLUCZ_LIMITU,)
        )
    assert limit_s(baza) == 900.0
    assert limit_s(baza, 2) == 120.0


def test_panel_uruchamia_serwer(monkeypatch: pytest.MonkeyPatch) -> None:
    wywolania: list[dict[str, object]] = []

    def udawany_serwer(aplikacja: object, **opcje: object) -> None:
        wywolania.append(opcje)

    monkeypatch.setattr(cli, "uruchom_serwer", udawany_serwer)
    monkeypatch.setattr(cli, "utworz_aplikacje", lambda: object())
    assert cli.main(["panel", "--port", "9999"]) == 0
    assert wywolania[0]["port"] == 9999
