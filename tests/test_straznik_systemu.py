"""Strażnik maszyny: testy nie mogą ruszyć prawdziwych usług, automatów ani konfiguracji maszyny."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pulsator.system import SystemowePolecenia
from tests.conftest import straznik
from tests.straznik_systemu import STRZEZONE, ZMIENNA_DZIENNIKA

_PRAWDZIWE_URUCHOM = SystemowePolecenia.uruchom


def _dziennik_testu(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Atrapy piszą do dziennika tego testu, żeby celowe wywołanie nie oblało całych testów."""
    dziennik = tmp_path / "zabronione.log"
    monkeypatch.setenv(ZMIENNA_DZIENNIKA, str(dziennik))
    return dziennik


@pytest.mark.parametrize("nazwa", STRZEZONE)
def test_polecenia_systemu_w_path_to_atrapy_straznika(nazwa: str) -> None:
    sciezka = shutil.which(nazwa)
    assert sciezka is not None
    assert Path(sciezka).parent == straznik().katalog_bin


def test_home_i_katalogi_danych_sa_tymczasowe() -> None:
    home = straznik().home
    assert Path.home() == home
    for zmienna in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        assert Path(os.environ[zmienna]).is_relative_to(home), zmienna
    assert "XDG_RUNTIME_DIR" not in os.environ, "szyna menedżera użytkownika poza zasięgiem"


def test_pulsator_w_path_to_testowany_kod_nie_zainstalowany_na_maszynie() -> None:
    """Zdalne polecenia udawanego ssh wołają `pulsator` z PATH: to ma być ten z testowanego kodu."""
    sciezka = shutil.which("pulsator")
    assert sciezka is not None
    assert Path(sciezka).parent == Path(sys.executable).parent


def test_prawdziwy_systemctl_w_podprocesie_trafia_w_atrape(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dziennik = _dziennik_testu(monkeypatch, tmp_path)
    wynik = subprocess.run(
        ["systemctl", "restart", "dyspozytor-centrala"], capture_output=True, text=True, check=False
    )
    assert wynik.returncode == 97
    assert "strażnik testów" in wynik.stderr
    (wpis,) = dziennik.read_text(encoding="utf-8").splitlines()
    assert wpis.startswith("systemctl restart dyspozytor-centrala\t")
    assert "test_prawdziwy_systemctl_w_podprocesie_trafia_w_atrape" in wpis


def test_warstwa_systemu_pulsatora_trafia_w_atrape(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Nawet niezablokowane SystemowePolecenia nie dosięgną prawdziwego systemctl ani crontaba."""
    dziennik = _dziennik_testu(monkeypatch, tmp_path)
    system = SystemowePolecenia()
    for polecenie in (["systemctl", "--user", "daemon-reload"], ["crontab", "-l"]):
        assert _PRAWDZIWE_URUCHOM(system, polecenie).kod == 97
    zapisane = [w.split("\t")[0] for w in dziennik.read_text(encoding="utf-8").splitlines()]
    assert zapisane == ["systemctl --user daemon-reload", "crontab -l"]


def test_dziennik_straznika_jest_pusty() -> None:
    """Dotąd żaden test nie zawołał prawdziwego polecenia; całe testy sprawdza koniec sesji."""
    assert straznik().wywolania() == []


def test_koniec_sesji_oblewa_testy_po_zabronionym_wywolaniu(tmp_path: Path) -> None:
    """Osobny pytest z testem wołającym systemctl kończy się porażką mimo zielonego testu."""
    katalog = tmp_path / "proba"
    (katalog / "tests").mkdir(parents=True)
    zrodla = Path(__file__).parent
    for nazwa in ("__init__.py", "conftest.py", "straznik_systemu.py", "przegladarka.py"):
        shutil.copy(zrodla / nazwa, katalog / "tests" / nazwa)
    shutil.copy(zrodla / "udawany_ssh.py", katalog / "tests" / "udawany_ssh.py")
    (katalog / "tests" / "test_zly.py").write_text(
        "import subprocess\n\n\ndef test_zly():\n"
        "    subprocess.run(['systemctl', 'restart', 'cudza.service'], check=False)\n",
        encoding="utf-8",
    )
    srodowisko = {k: v for k, v in os.environ.items() if k != ZMIENNA_DZIENNIKA}
    srodowisko["PYTHONPATH"] = os.pathsep.join([str(katalog), str(zrodla.parent)])
    wynik = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_zly.py"],
        cwd=katalog,
        env=srodowisko,
        capture_output=True,
        text=True,
        check=False,
    )
    assert "1 passed" in wynik.stdout, wynik.stdout + wynik.stderr
    assert wynik.returncode == pytest.ExitCode.TESTS_FAILED, wynik.stdout
    assert "systemctl restart cudza.service" in wynik.stdout
