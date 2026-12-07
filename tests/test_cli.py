"""Testy punktu wejścia pulsator."""

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.dostep import Dostep, haslo_pasuje, ustaw_haslo
from pulsator.harmonogram import HarmonogramCron, UdawanyHarmonogram, sciezka_pulsatora
from pulsator.harmonogram.cron import URUCHOM_W_TLE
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
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: UdawanePolecenia())
    assert cli.main(["panel"]) == 0
    assert wywolania[0]["host"] == "0.0.0.0"
    assert wywolania[0]["port"] == 8790
    assert isinstance(wywolania[0]["aplikacja"]["dostep"], Dostep)  # type: ignore[index]


def test_S32_port_ustawialny(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    ustaw_haslo("dobre-haslo-123")
    wywolania = _udawany_serwer(monkeypatch)
    monkeypatch.setattr(cli, "utworz_aplikacje", lambda **opcje: object())
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: UdawanePolecenia())
    assert cli.main(["panel", "--port", "9999"]) == 0
    assert wywolania[0]["port"] == 9999


def test_S30_S31_panel_dostaje_harmonogram_systemu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Panel z wiersza poleceń steruje automatami Pulsatora przez harmonogram systemu."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    ustaw_haslo("dobre-haslo-123")
    harmonogram = UdawanyHarmonogram()
    opcje_aplikacji: list[dict[str, object]] = []

    def udawana_aplikacja(**opcje: object) -> object:
        opcje_aplikacji.append(opcje)
        return object()

    monkeypatch.setattr(cli, "uruchom_serwer", lambda *_, **__: None)
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: UdawanePolecenia())
    monkeypatch.setattr(cli, "harmonogram_systemu", lambda _: harmonogram)
    monkeypatch.setattr(cli, "utworz_aplikacje", udawana_aplikacja)
    assert cli.main(["panel"]) == 0
    assert opcje_aplikacji[0]["harmonogram"] is harmonogram


def test_harmonogram_systemu_wybiera_cron_na_linuksie(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.system", lambda: "Linux")
    assert isinstance(cli.harmonogram_systemu(UdawanePolecenia()), HarmonogramCron)


def test_S30_sciezka_pulsatora_wskazuje_plik_obok_pythona(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S30: `python -m pulsator panel` spoza PATH znajduje `pulsator` w katalogu Pythona."""
    py = tmp_path / "python"
    py.write_text("", encoding="utf-8")
    binarka = tmp_path / ("pulsator.exe" if sys.platform == "win32" else "pulsator")
    binarka.write_text("", encoding="utf-8")
    monkeypatch.setattr("shutil.which", lambda _: None)
    assert sciezka_pulsatora(str(py)) == str(binarka)


def test_sciezka_pulsatora_wraca_do_nazwy_gdy_brak_pliku(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    py = tmp_path / "python"
    py.write_text("", encoding="utf-8")
    monkeypatch.setattr("shutil.which", lambda _: None)
    assert sciezka_pulsatora(str(py)) == "pulsator"


def test_S30_harmonogram_systemu_przekazuje_sciezke_pulsatora(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr(cli, "sciezka_pulsatora", lambda: "/opt/venv/bin/pulsator")
    oczekiwane = ("sh", "-c", URUCHOM_W_TLE, "/opt/venv/bin/pulsator", "pulsator:abc")
    polecenia = UdawanePolecenia({oczekiwane: WynikPolecenia(0, "", "")})
    h = cli.harmonogram_systemu(polecenia)
    assert isinstance(h, HarmonogramCron)
    h.uruchom_teraz("pulsator:abc")
    assert polecenia.wywolania == [list(oczekiwane)]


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


def test_panel_trzyma_polaczenie_dluzej_niz_odstep_odswiezania(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Serwer nie zamyka połączenia między odświeżeniami panelu, więc POST go nie traci."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    ustaw_haslo("dobre-haslo-123")
    wywolania = _udawany_serwer(monkeypatch)
    monkeypatch.setattr(cli, "utworz_aplikacje", lambda **opcje: object())
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: UdawanePolecenia())
    assert cli.main(["panel"]) == 0

    panel_js = Path(cli.__file__).parent / "panel" / "statyczne" / "panel.js"
    odswiezanie = re.search(r"ODSWIEZANIE_MS = (\d+)", panel_js.read_text(encoding="utf-8"))
    assert odswiezanie is not None
    assert wywolania[0]["timeout_keep_alive"] == cli.UTRZYMANIE_POLACZENIA_S
    assert cli.UTRZYMANIE_POLACZENIA_S * 1000 >= 2 * int(odswiezanie.group(1))
