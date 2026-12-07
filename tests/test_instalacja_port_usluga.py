"""Testy zajętego portu przy instalacji i usługi, która po instalacji nie wstaje (S43)."""

import json
from datetime import timedelta
from pathlib import Path

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.instalacja import BladInstalacji
from pulsator.instalacja.kontrola import DZIENNIK_LINUX, LIMIT_STARTU_S
from pulsator.instalacja.pelna import zainstaluj_i_sprawdz
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zbieracz import zapisz_obieg
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ
from tests.test_instalacja import (
    LINUX_OK,
    UdawanaUsluga,
    _bez_pytania,
    _kontekst,
    _udawane,
    _z_haslem,
)

WOLNY = WynikPolecenia(0, "", "")
OBCY_PID = "1753366"
OBCY = "python3 -m http.server 8790 --bind 127.0.0.1"
PANEL = "/root/.local/share/uv/tools/pulsator/bin/python -m pulsator panel --host 127.0.0.1"
JEDNOSTKA = Path("dom") / ".config" / "systemd" / "user" / "pulsator.service"
DZIENNIK = (
    "INFO:     Waiting for application startup.\n"
    "ERROR:    [Errno 98] error while attempting to bind on address ('127.0.0.1', 8790):"
    " address already in use\n"
)


def _ss(port: int, pid: str | None = None) -> tuple[tuple[str, ...], WynikPolecenia]:
    """Wydruk `ss` dla portu: pusty, gdy wolny, inaczej linia LISTEN z numerem procesu."""
    linia = f'LISTEN 0 2048 127.0.0.1:{port} 0.0.0.0:* users:(("python",pid={pid},fd=14))\n'
    return ("ss", "-H", "-ltnp", "sport", "=", f":{port}"), WynikPolecenia(
        0, linia if pid else "", ""
    )


def _ps(pid: str, polecenie: str) -> tuple[tuple[str, ...], WynikPolecenia]:
    return ("ps", "-o", "args=", "-p", pid), WynikPolecenia(0, polecenie + "\n", "")


def _podepnij(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza, polecenia: UdawanePolecenia
) -> list[float]:
    """CLI z udawanym systemem i bez prawdziwego czekania; zwraca listę przeczekanych sekund."""
    przeczekane: list[float] = []
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "czekaj", przeczekane.append)
    monkeypatch.setattr(cli, "pytaj_o_haslo", _bez_pytania)
    monkeypatch.setattr(
        cli,
        "kontekst_instalacji",
        lambda host, port: _z_haslem(_kontekst(tmp_path, "Linux", host=host, port=port)),
    )
    return przeczekane


def test_zdalna_instalacja_przy_zajetym_porcie_bierze_nastepny_wolny(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S43: --zdalny przy obcym procesie na 8790 zakłada usługę na 8791 i mówi, czemu."""
    polecenia = UdawanaUsluga(
        baza.sciezka, *LINUX_OK, _ss(8790, OBCY_PID), _ps(OBCY_PID, OBCY), _ss(8791)
    )
    _podepnij(monkeypatch, tmp_path, baza, polecenia)
    assert cli.main(["zainstaluj", "--zdalny"]) == 0
    assert '"--port" "8791"' in (tmp_path / JEDNOSTKA).read_text(encoding="utf-8")
    wyjscie = capsys.readouterr().out
    opis = json.loads(wyjscie.strip().splitlines()[-1])
    assert opis["port"] == 8791
    (zdanie,) = opis["komunikaty"]
    assert "8790" in zdanie and "8791" in zdanie and OBCY in zdanie and OBCY_PID in zdanie
    assert zdanie in wyjscie.splitlines()
    # Obcego procesu nikt nie zatrzymuje ani nie zabija.
    assert not any(w[0] in ("kill", "pkill", "fuser") for w in polecenia.wywolania)


def test_zdalna_instalacja_zostawia_port_ktory_trzyma_panel_pulsatora(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza
) -> None:
    """S43: ponowna instalacja (aktualizacja) nie ucieka z portu własnego, działającego panelu."""
    polecenia = UdawanaUsluga(baza.sciezka, *LINUX_OK, _ss(8790, "77"), _ps("77", PANEL))
    _podepnij(monkeypatch, tmp_path, baza, polecenia)
    assert cli.main(["zainstaluj", "--zdalny"]) == 0
    assert '"--port" "8790"' in (tmp_path / JEDNOSTKA).read_text(encoding="utf-8")


def test_zdalna_instalacja_wraca_na_port_panelu_gdy_8790_trzyma_obcy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza
) -> None:
    """S43: kolejna aktualizacja zostaje na 8791, na którym już działa panel Pulsatora."""
    polecenia = UdawanaUsluga(
        baza.sciezka,
        *LINUX_OK,
        _ss(8790, OBCY_PID),
        _ps(OBCY_PID, OBCY),
        _ss(8791, "77"),
        _ps("77", PANEL),
    )
    _podepnij(monkeypatch, tmp_path, baza, polecenia)
    assert cli.main(["zainstaluj", "--zdalny"]) == 0
    assert '"--port" "8791"' in (tmp_path / JEDNOSTKA).read_text(encoding="utf-8")


def test_zdalna_instalacja_bez_wolnego_portu_do_8799_konczy_bledem(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    zajete = [_ss(port, OBCY_PID) for port in range(8790, 8800)]
    polecenia = UdawanaUsluga(baza.sciezka, *LINUX_OK, *zajete, _ps(OBCY_PID, OBCY))
    _podepnij(monkeypatch, tmp_path, baza, polecenia)
    assert cli.main(["zainstaluj", "--zdalny"]) == 1
    assert "8799" in capsys.readouterr().err
    assert not (tmp_path / JEDNOSTKA).exists()
    assert ["ss", "-H", "-ltnp", "sport", "=", ":8800"] not in polecenia.wywolania


def test_zwykla_instalacja_przy_zajetym_porcie_konczy_bledem_bez_uslugi(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S43: komputer główny nie zmienia portu sam: błąd z opisem procesu i podpowiedzią --port."""
    polecenia = UdawanaUsluga(baza.sciezka, *LINUX_OK, _ss(8790, OBCY_PID), _ps(OBCY_PID, OBCY))
    _podepnij(monkeypatch, tmp_path, baza, polecenia)
    assert cli.main(["zainstaluj"]) == 1
    wydruk = capsys.readouterr()
    assert OBCY in wydruk.err and OBCY_PID in wydruk.err and "--port" in wydruk.err
    assert "zainstalowany" not in wydruk.out
    assert not (tmp_path / JEDNOSTKA).exists()
    assert not any(w[0] in ("systemctl", "loginctl") for w in polecenia.wywolania)


def test_usluga_ktora_nie_wstaje_konczy_instalacje_bledem_z_dziennikiem(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S43: systemd restartuje usługę w kółko, więc instalacja kończy się błędem, nie sukcesem."""
    polecenia = _udawane(
        *LINUX_OK,
        (
            ("systemctl", "--user", "is-active", "pulsator.service"),
            WynikPolecenia(3, "activating\n", ""),
        ),
        (
            (*DZIENNIK_LINUX, "-n", "15", "--no-pager", "-o", "cat"),
            WynikPolecenia(0, DZIENNIK, ""),
        ),
    )  # fmt: skip
    przeczekane = _podepnij(monkeypatch, tmp_path, baza, polecenia)
    assert cli.main(["zainstaluj", "--zdalny"]) == 1
    wydruk = capsys.readouterr()
    assert "usługa nie działa" in wydruk.err
    assert "address already in use" in wydruk.err
    assert "journalctl --user -u pulsator.service" in wydruk.err
    assert "{" not in wydruk.out and "zainstalowany" not in wydruk.out
    assert sum(przeczekane) == LIMIT_STARTU_S == 30


def test_dzialajaca_usluga_bez_obiegu_zbieracza_tez_konczy_bledem(
    tmp_path: Path, baza: Baza
) -> None:
    """S43: sama działająca usługa nie wystarcza; zbieracz musi zapisać obieg po instalacji."""
    aktywna = (
        ("systemctl", "--user", "is-active", "pulsator.service"),
        WynikPolecenia(0, "active\n", ""),
    )
    kontekst = _z_haslem(_kontekst(tmp_path, "Linux"))
    with pytest.raises(BladInstalacji, match="zbieracz nie skończył pierwszego obiegu"):
        zainstaluj_i_sprawdz(
            kontekst,
            _udawane(*LINUX_OK, aktywna),
            baza,
            StalyZegar(TERAZ),
            _bez_pytania,
            lambda _s: None,
        )


def test_obieg_sprzed_instalacji_nie_liczy_sie_za_dowod(tmp_path: Path, baza: Baza) -> None:
    """S43: stary wiersz maszyny i obieg poprzedniej usługi nie robią z instalacji sukcesu."""
    zapisz_obieg(baza, TERAZ - timedelta(minutes=1))
    kontekst = _z_haslem(_kontekst(tmp_path, "Linux"))
    with pytest.raises(BladInstalacji, match="nie wstała w ciągu 30 s"):
        zainstaluj_i_sprawdz(
            kontekst, _udawane(*LINUX_OK), baza, StalyZegar(TERAZ), _bez_pytania, lambda _s: None
        )
