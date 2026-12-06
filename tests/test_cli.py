"""Testy punktu wejścia pulsator."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.dostep import Dostep, haslo_pasuje, ustaw_haslo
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


def _udawany_serwer(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    wywolania: list[dict[str, object]] = []

    def udawany_serwer(aplikacja: object, **opcje: object) -> None:
        wywolania.append({"aplikacja": aplikacja, **opcje})

    monkeypatch.setattr(cli, "uruchom_serwer", udawany_serwer)
    return wywolania


def test_S32_panel_slucha_na_wszystkich_adresach_na_porcie_8790(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S32: domyślnie 0.0.0.0:8790, czyli panel widać pod adresem komputera w sieci."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    ustaw_haslo("dobre-haslo-123")
    wywolania = _udawany_serwer(monkeypatch)
    monkeypatch.setattr(cli, "utworz_aplikacje", lambda **opcje: opcje)
    assert cli.main(["panel"]) == 0
    assert wywolania[0]["host"] == "0.0.0.0"
    assert wywolania[0]["port"] == 8790
    assert isinstance(wywolania[0]["aplikacja"]["dostep"], Dostep)  # type: ignore[index]


def test_S32_port_ustawialny(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    ustaw_haslo("dobre-haslo-123")
    wywolania = _udawany_serwer(monkeypatch)
    monkeypatch.setattr(cli, "utworz_aplikacje", lambda **opcje: object())
    assert cli.main(["panel", "--port", "9999"]) == 0
    assert wywolania[0]["port"] == 9999


def test_S33_panel_bez_hasla_nie_startuje_i_mowi_jak_je_ustawic(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    wywolania = _udawany_serwer(monkeypatch)
    assert cli.main(["panel"]) == 1
    assert wywolania == []
    assert "pulsator haslo" in capsys.readouterr().err


def _wpisz(monkeypatch: pytest.MonkeyPatch, *hasla: str) -> None:
    kolejne = iter(hasla)
    monkeypatch.setattr(cli, "pobierz_haslo", lambda _: next(kolejne))


def test_haslo_zapisuje_tylko_skrot_w_pliku_ustawien(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    _wpisz(monkeypatch, "moje-tajne-haslo", "moje-tajne-haslo")
    assert cli.main(["haslo"]) == 0
    plik = tmp_path / "pulsator" / "ustawienia.json"
    assert plik.exists()
    tresc = plik.read_text(encoding="utf-8")
    assert "moje-tajne-haslo" not in tresc
    assert haslo_pasuje("moje-tajne-haslo", json.loads(tresc)["haslo_skrot"])
    if os.name == "posix":
        assert stat.S_IMODE(plik.stat().st_mode) == 0o600


def test_haslo_rozne_albo_krotkie_nie_zapisuje(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    _wpisz(monkeypatch, "moje-tajne-haslo", "inne-haslo-xyz")
    assert cli.main(["haslo"]) == 1
    _wpisz(monkeypatch, "krotkie")
    assert cli.main(["haslo"]) == 1
    assert not (tmp_path / "pulsator" / "ustawienia.json").exists()
