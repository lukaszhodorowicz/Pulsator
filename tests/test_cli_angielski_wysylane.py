"""Testy: z angielskimi nazwami Pulsator zapisuje w crontabie i wysyła przez SSH polskie (S16)."""

from pathlib import Path

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ
from tests.test_komputer_dodaj import Glowny, glowny  # noqa: F401
from tests.test_sledzenie import CRONTAB, PROGRAM, UdawanyCrontab, _przygotuj
from tests.udawany_zdalny import przygotuj_zdalny

POCZATEK_SSH = ["-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
SRODOWISKO = (
    'PATH="$HOME/.local/bin:$PATH"; export PATH; [ -n "${XDG_RUNTIME_DIR:-}" ] '
    '|| [ ! -d "/run/user/$(id -u)" ] || export XDG_RUNTIME_DIR="/run/user/$(id -u)"; '
)
PAKIET = '"$HOME/.cache/pulsator/pulsator-0a1b2c3.tar.gz"'
UV = 'sh -c \'PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"; export PATH; '
# Polecenia `komputer dodaj vps --nazwa Serwer` i `komputer usun Serwer --odinstaluj` sprzed zmiany.
OCZEKIWANE_SSH = [
    [*POCZATEK_SSH, "-n", "--", "vps", "uname -sm"],
    [*POCZATEK_SSH, "-n", "--", "vps", UV + "command -v uv'"],
    [
        *POCZATEK_SSH,
        "--",
        "vps",
        'sh -c \'mkdir -p "$HOME/.cache/pulsator" && cat > '
        + PAKIET
        + " && wc -c < "
        + PAKIET
        + "'",
    ],
    [
        *POCZATEK_SSH,
        "-n",
        "--",
        "vps",
        UV + "uv tool install --force " + PAKIET + " && rm -f " + PAKIET + "'",
    ],
    [*POCZATEK_SSH, "-n", "--", "vps", SRODOWISKO + "pulsator zainstaluj --zdalny --jezyk pl"],
    [*POCZATEK_SSH, "-n", "--", "vps", SRODOWISKO + "pulsator --version --json"],
    [*POCZATEK_SSH, "-n", "--", "vps", SRODOWISKO + "pulsator stan --json"],
    [*POCZATEK_SSH, "-n", "--", "vps", SRODOWISKO + "pulsator odinstaluj"],
]


@pytest.mark.parametrize(
    ("dodaj", "usun"),
    [
        (
            ["komputer", "dodaj", "vps", "--nazwa", "Serwer"],
            ["komputer", "usun", "Serwer", "--odinstaluj"],
        ),
        (
            ["computer", "add", "vps", "--name", "Serwer"],
            ["computer", "remove", "Serwer", "--uninstall"],
        ),
    ],
    ids=["pl", "en"],
)
def test_polecenia_przez_ssh_identyczne_jak_przed_zmiana(
    glowny: Glowny,  # noqa: F811
    dodaj: list[str],
    usun: list[str],
) -> None:
    """Polskie i angielskie wywołanie wysyła przez udawany ssh bajt w bajt te same polecenia."""
    przygotuj_zdalny(glowny.ssh, "vps")
    assert cli.main(dodaj) == 0, glowny.capsys.readouterr().err
    assert cli.main(usun) == 0, glowny.capsys.readouterr().err
    assert [w["argv"] for w in glowny.ssh.wywolania()] == OCZEKIWANE_SSH


def _crontab_po_cli(
    monkeypatch: pytest.MonkeyPatch, katalog: Path, argumenty: list[str]
) -> tuple[str, str]:
    """Crontab po `pulsator <argumenty>` na świeżej bazie z wpisami z CRONTAB; zwraca też id."""
    katalog.mkdir()
    baza = Baza(katalog / "pulsator.sqlite")
    _klient, polecenia, mapa = _przygotuj(baza)
    assert isinstance(polecenia, UdawanyCrontab)
    cel = mapa["pobierz"].id
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "zegar_systemu", lambda: StalyZegar(TERAZ))
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "sciezka_pulsatora", lambda: PROGRAM)
    assert cli.main([a.replace("{id}", cel) for a in argumenty]) == 0
    baza.zamknij()
    return polecenia.crontab, cel


def test_S16_wiersz_crontaba_po_sledz_wynik_identyczny_po_polsku_i_angielsku(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """S16: »Śledź wynik« w panelu, `akcja … sledz` i `action … track` dają ten sam crontab."""
    baza = Baza(tmp_path / "panel.sqlite")
    klient, polecenia, mapa = _przygotuj(baza)
    cel = mapa["pobierz"].id
    assert klient.post(f"/api/automat/{cel}/sledz").status_code == 200
    oczekiwany = CRONTAB.replace(
        "*/15 * * * * ~/bin/pobierz.sh -q >> ~/pobierz.log 2>&1\n",
        f"*/15 * * * * {PROGRAM} uruchom {cel}\n",
    )
    assert polecenia.crontab == oczekiwany

    po_polsku = _crontab_po_cli(monkeypatch, tmp_path / "pl", ["akcja", "{id}", "sledz"])
    po_angielsku = _crontab_po_cli(monkeypatch, tmp_path / "en", ["action", "{id}", "track"])
    capsys.readouterr()
    assert po_polsku == po_angielsku == (oczekiwany, cel)
