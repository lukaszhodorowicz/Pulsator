"""Testy instalacji przez SSH: `--zdalny`, systemd bez XDG_RUNTIME_DIR, domeny launchd (S34)."""

import json
import plistlib
from pathlib import Path

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.dostep import haslo_pasuje, ma_haslo, sciezka_ustawien, wczytaj_ustawienia
from pulsator.instalacja import (
    HOST_LOKALNY,
    BladInstalacji,
    Kontekst,
    katalog_sesji,
    zainstaluj,
)
from pulsator.system import UdawanePolecenia, WynikPolecenia
from tests.conftest import TESTOWA_WERSJA
from tests.test_instalacja import (
    LINUX_OK,
    OK,
    UdawanaUsluga,
    _bez_pytania,
    _kontekst,
    _udawane,
    _z_haslem,
)

LINGER_ROOT = ("loginctl", "show-user", "root", "--property=Linger", "--value")
BEZ_SZYNY = WynikPolecenia(1, "", "Failed to connect to bus: No medium found")
PLIST = "pl.pulsator.panel.plist"
BRAK_DOMENY = WynikPolecenia(113, "", "Could not find domain for user gui: 501")


def _systemctl_z_katalogiem(katalog: Path) -> list[tuple[tuple[str, ...], WynikPolecenia]]:
    """Udawany systemd sesji SSH: bez XDG_RUNTIME_DIR nie ma szyny, z nim polecenia działają."""
    czynnosci = (["daemon-reload"], ["enable", "pulsator.service"], ["restart", "pulsator.service"])
    wyniki: list[tuple[tuple[str, ...], WynikPolecenia]] = []
    for czynnosc in czynnosci:
        wyniki.append((("systemctl", "--user", *czynnosc), BEZ_SZYNY))
        z_katalogiem = ("env", f"XDG_RUNTIME_DIR={katalog}", "systemctl", "--user", *czynnosc)
        wyniki.append((z_katalogiem, OK))
    return wyniki


def _kontekst_ssh(tmp_path: Path, katalog: Path) -> Kontekst:
    return _kontekst(tmp_path, "Linux", uzytkownik="root", uid=0, katalog_sesji=katalog)


def test_katalog_sesji_tylko_gdy_brak_xdg_runtime_dir(tmp_path: Path) -> None:
    """Sesja SSH bez XDG_RUNTIME_DIR dostaje /run/user/<uid>; ustawionej zmiennej nie ruszamy."""
    assert katalog_sesji({}, 0, tmp_path) == tmp_path / "0"
    assert katalog_sesji({"XDG_RUNTIME_DIR": "/run/user/0"}, 0, tmp_path) is None
    assert katalog_sesji({}, None, tmp_path) is None


def test_linux_ssh_bez_xdg_runtime_dir_zaklada_usluge(tmp_path: Path, baza: Baza) -> None:
    """S35: Linger=yes i /run/user/0 istnieje, więc systemctl --user dostaje XDG_RUNTIME_DIR."""
    katalog = tmp_path / "run" / "0"
    katalog.mkdir(parents=True)
    kontekst = _z_haslem(_kontekst_ssh(tmp_path, katalog))
    polecenia = _udawane(
        (LINGER_ROOT, WynikPolecenia(0, "yes\n", "")), *_systemctl_z_katalogiem(katalog)
    )
    gdzie = zainstaluj(kontekst, polecenia, baza, _bez_pytania)
    assert Path(gdzie).exists()
    srodowisko = ["env", f"XDG_RUNTIME_DIR={katalog}", "systemctl", "--user"]
    assert polecenia.wywolania == [
        list(LINGER_ROOT),
        [*srodowisko, "daemon-reload"],
        [*srodowisko, "enable", "pulsator.service"],
        [*srodowisko, "restart", "pulsator.service"],
    ]


def test_linux_ssh_bez_katalogu_sesji_wola_zwykly_systemctl(tmp_path: Path, baza: Baza) -> None:
    """Gdy /run/user/<uid> nie istnieje, polecenie zostaje bez zmian, a błąd radzi, co zrobić."""
    katalog = tmp_path / "run" / "0"
    kontekst = _z_haslem(_kontekst_ssh(tmp_path, katalog))
    polecenia = _udawane(
        (LINGER_ROOT, WynikPolecenia(0, "yes\n", "")), *_systemctl_z_katalogiem(katalog)
    )
    with pytest.raises(BladInstalacji, match="Failed to connect to bus") as blad:
        zainstaluj(kontekst, polecenia, baza, _bez_pytania)
    assert polecenia.wywolania[-1] == ["systemctl", "--user", "daemon-reload"]
    assert "loginctl enable-linger root" in str(blad.value)


def test_linux_ssh_linger_wylaczony_i_odmowa_podaje_polecenie(tmp_path: Path, baza: Baza) -> None:
    """Linger wyłączony i nie da się go włączyć: błąd z poleceniem do wpisania, bez usługi."""
    katalog = tmp_path / "run" / "0"
    kontekst = _z_haslem(_kontekst_ssh(tmp_path, katalog))
    polecenia = _udawane(
        (LINGER_ROOT, WynikPolecenia(0, "no\n", "")),
        (("loginctl", "enable-linger", "root"), WynikPolecenia(1, "", "Access denied")),
    )
    with pytest.raises(BladInstalacji, match="sudo loginctl enable-linger root"):
        zainstaluj(kontekst, polecenia, baza, _bez_pytania)
    assert all("systemctl" not in w for w in polecenia.wywolania)


def test_zdalna_instalacja_losuje_haslo_bez_pytania(tmp_path: Path, baza: Baza) -> None:
    """S33: bez pytania; skrót wylosowanego hasła leży w ustawienia.json jak przy zwykłej."""
    kontekst = _kontekst(tmp_path, "Linux", host=HOST_LOKALNY)
    zainstaluj(kontekst, _udawane(*LINUX_OK), baza, _bez_pytania, losuj_haslo=True)
    plik = sciezka_ustawien(kontekst.dane)
    assert ma_haslo(plik)
    assert plik.stat().st_mode & 0o777 == 0o600


def test_zdalna_instalacja_zostawia_istniejace_haslo(tmp_path: Path, baza: Baza) -> None:
    kontekst = _z_haslem(_kontekst(tmp_path, "Linux", host=HOST_LOKALNY))
    zainstaluj(kontekst, _udawane(*LINUX_OK), baza, _bez_pytania, losuj_haslo=True)
    skrot = wczytaj_ustawienia(sciezka_ustawien(kontekst.dane))["haslo_skrot"]
    assert haslo_pasuje("stare-haslo-1", skrot)


def _cli_zdalny(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza, polecenia: UdawanePolecenia
) -> Path:
    dane = tmp_path / "xdg" / "pulsator"
    monkeypatch.setattr(cli, "czekaj", lambda _s: None)
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(
        cli,
        "kontekst_instalacji",
        lambda host, port: _kontekst(
            tmp_path, "Linux", dane=dane, host=host, port=port, maszyna="x86_64"
        ),
    )
    monkeypatch.setattr(cli, "pytaj_o_haslo", _bez_pytania)
    return dane


def test_pulsator_zainstaluj_zdalny_panel_tylko_lokalnie_i_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S34: --zdalny nie pyta o hasło, panel na 127.0.0.1, ostatnia linia to JSON, kod 0."""
    dane = _cli_zdalny(monkeypatch, tmp_path, baza, UdawanaUsluga(baza.sciezka, *LINUX_OK))
    assert cli.main(["zainstaluj", "--zdalny"]) == 0
    jednostka = tmp_path / "dom" / ".config" / "systemd" / "user" / "pulsator.service"
    tresc = jednostka.read_text(encoding="utf-8")
    assert '"--host" "127.0.0.1"' in tresc
    assert "0.0.0.0" not in tresc
    wyjscie = capsys.readouterr().out
    assert str(sciezka_ustawien(dane)) in wyjscie
    assert json.loads(wyjscie.strip().splitlines()[-1]) == {
        "wersja": TESTOWA_WERSJA.numer,
        "commit": TESTOWA_WERSJA.commit,
        "system": "Linux",
        "maszyna": "x86_64",
        "port": 8790,
        "komunikaty": [],
    }
    assert ma_haslo(sciezka_ustawien(dane))


def test_pulsator_zainstaluj_zdalny_nie_wychodzi_na_siec_mimo_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza
) -> None:
    """--zdalny wygrywa z --host: panel na serwerze nie może wyjść na publiczny adres."""
    _cli_zdalny(monkeypatch, tmp_path, baza, UdawanaUsluga(baza.sciezka, *LINUX_OK))
    assert cli.main(["zainstaluj", "--zdalny", "--host", "0.0.0.0", "--port", "9000"]) == 0
    jednostka = tmp_path / "dom" / ".config" / "systemd" / "user" / "pulsator.service"
    assert '"--host" "127.0.0.1" "--port" "9000"' in jednostka.read_text(encoding="utf-8")


def test_pulsator_zainstaluj_zdalny_blad_bez_json_i_kod_1(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _cli_zdalny(monkeypatch, tmp_path, baza, _udawane())
    assert cli.main(["zainstaluj", "--zdalny"]) == 1
    wydruk = capsys.readouterr()
    assert "enable-linger" in wydruk.err
    assert "{" not in wydruk.out


def test_mac_ssh_zalogowany_przy_ekranie_laduje_do_gui(tmp_path: Path, baza: Baza) -> None:
    """S34: domena gui/<uid> istnieje, więc agent idzie do niej także z sesji SSH."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin", host=HOST_LOKALNY))
    plik = tmp_path / "dom" / "Library" / "LaunchAgents" / PLIST
    polecenia = _udawane(
        (("launchctl", "print", "gui/501"), OK),
        (("launchctl", "bootstrap", "gui/501", str(plik)), OK),
    )
    zainstaluj(kontekst, polecenia, baza, _bez_pytania)
    assert polecenia.wywolania[-1] == ["launchctl", "bootstrap", "gui/501", str(plik)]
    assert "127.0.0.1" in plistlib.loads(plik.read_bytes())["ProgramArguments"]


def test_mac_ssh_bez_logowania_przy_ekranie_laduje_do_user(tmp_path: Path, baza: Baza) -> None:
    """S34: nikt nie jest zalogowany przy ekranie (brak gui/<uid>), agent idzie do user/<uid>."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    plik = tmp_path / "dom" / "Library" / "LaunchAgents" / PLIST
    polecenia = _udawane(
        (("launchctl", "print", "gui/501"), BRAK_DOMENY),
        (("launchctl", "bootstrap", "user/501", str(plik)), OK),
    )
    assert zainstaluj(kontekst, polecenia, baza, _bez_pytania) == str(plik)
    assert polecenia.wywolania == [
        ["launchctl", "print", "gui/501"],
        ["launchctl", "bootout", "gui/501/pl.pulsator.panel"],
        ["launchctl", "bootout", "user/501/pl.pulsator.panel"],
        ["launchctl", "bootstrap", "user/501", str(plik)],
    ]


def test_mac_ssh_odmowa_w_user_daje_czytelny_blad(tmp_path: Path, baza: Baza) -> None:
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    plik = tmp_path / "dom" / "Library" / "LaunchAgents" / PLIST
    odmowa = WynikPolecenia(5, "", "Bootstrap failed: 5: Input/output error")
    polecenia = _udawane(
        (("launchctl", "print", "gui/501"), BRAK_DOMENY),
        (("launchctl", "bootstrap", "user/501", str(plik)), odmowa),
    )
    with pytest.raises(BladInstalacji, match="Input/output error") as blad:
        zainstaluj(kontekst, polecenia, baza, _bez_pytania)
    assert "Zaloguj się przy ekranie" in str(blad.value)
    assert "pulsator zainstaluj" in str(blad.value)
