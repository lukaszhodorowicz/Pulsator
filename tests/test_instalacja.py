"""Testy instalacji na udawanym systemie: jednostka systemd, plist, zadanie schtasks (S34, S35)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pulsator.baza import Baza
from pulsator.dostep import ma_haslo, sciezka_ustawien, ustaw_haslo
from pulsator.instalacja import BladInstalacji, Kontekst, odinstaluj, zainstaluj
from pulsator.instalacja.linux import KLUCZ_LINGER, tresc_jednostki
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zbieracz import zapisz_obieg

OK = WynikPolecenia(0, "", "")
PROGRAM = ["/home/jan/.local/share/uv/tools/pulsator/bin/python", "-m", "pulsator"]
PANEL = [*PROGRAM, "--jezyk-z-danych", "panel", "--host", "0.0.0.0", "--port", "8790"]


def _kontekst(tmp_path: Path, system: str, **inne: object) -> Kontekst:
    opcje: dict[str, object] = {
        "system": system,
        "dom": tmp_path / "dom",
        "uzytkownik": "jan",
        "program": PROGRAM,
        "dane": tmp_path / "dane",
        "srodowisko": {"PATH": "/home/jan/.local/bin:/usr/bin"},
        "uid": 501,
    }
    opcje.update(inne)
    return Kontekst(**opcje)  # type: ignore[arg-type]


def _bez_pytania(_: str) -> str:
    raise AssertionError("instalacja nie powinna pytać o hasło")


def _udawane(*wyniki: tuple[tuple[str, ...], WynikPolecenia]) -> UdawanePolecenia:
    return UdawanePolecenia(dict(wyniki))


class UdawanaUsluga(UdawanePolecenia):
    """Udawany systemd, w którym start usługi kończy się obiegiem zbieracza w podanej bazie."""

    def __init__(self, sciezka_bazy: Path, *wyniki: tuple[tuple[str, ...], WynikPolecenia]) -> None:
        super().__init__(dict(wyniki))
        self.sciezka_bazy = sciezka_bazy

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        wynik = super().uruchom(polecenie, kodowanie, limit_s, wejscie)
        if polecenie[-2:] == ["restart", "pulsator.service"] and wynik.kod == 0:
            zdalna = Baza(self.sciezka_bazy)
            zapisz_obieg(zdalna, datetime.now(UTC) + timedelta(seconds=1))
            zdalna.zamknij()
        if polecenie[-2:] == ["is-active", "pulsator.service"]:
            return WynikPolecenia(0, "active\n", "")
        return wynik


def _z_haslem(kontekst: Kontekst) -> Kontekst:
    ustaw_haslo("stare-haslo-1", sciezka_ustawien(kontekst.dane))
    return kontekst


LINUX_OK = (
    (
        ("loginctl", "show-user", "jan", "--property=Linger", "--value"),
        WynikPolecenia(0, "no\n", ""),
    ),
    (("loginctl", "enable-linger", "jan"), OK),
    (("systemctl", "--user", "daemon-reload"), OK),
    (("systemctl", "--user", "enable", "pulsator.service"), OK),
    (("systemctl", "--user", "restart", "pulsator.service"), OK),
)


def test_linux_jednostka_uzytkownika_z_panelem_w_sieci(tmp_path: Path, baza: Baza) -> None:
    """S34, S35: usługa użytkownika z panelem pod adresem komputera, startująca z menedżerem."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Linux"))
    polecenia = _udawane(*LINUX_OK)
    gdzie = zainstaluj(kontekst, polecenia, baza, _bez_pytania)
    plik = tmp_path / "dom" / ".config" / "systemd" / "user" / "pulsator.service"
    assert gdzie == str(plik)
    tresc = plik.read_text(encoding="utf-8")
    assert "ExecStart=" + " ".join(f'"{s}"' for s in PANEL) in tresc
    assert 'Environment="PATH=/home/jan/.local/bin:/usr/bin"' in tresc
    assert "Restart=on-failure" in tresc
    assert "WantedBy=default.target" in tresc


def test_linux_linger_przed_usluga_s35(tmp_path: Path, baza: Baza) -> None:
    """S35: loginctl enable-linger, żeby usługa ruszała po restarcie bez logowania."""
    polecenia = _udawane(*LINUX_OK)
    zainstaluj(_z_haslem(_kontekst(tmp_path, "Linux")), polecenia, baza, _bez_pytania)
    assert polecenia.wywolania[1:] == [
        ["loginctl", "enable-linger", "jan"],
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "pulsator.service"],
        ["systemctl", "--user", "restart", "pulsator.service"],
    ]
    assert baza.ustawienie(KLUCZ_LINGER) == "1"


def test_linux_wlaczonego_lingera_nie_rusza(tmp_path: Path, baza: Baza) -> None:
    jest = WynikPolecenia(0, "yes\n", "")
    polecenia = _udawane(*LINUX_OK[2:], (LINUX_OK[0][0], jest))
    zainstaluj(_z_haslem(_kontekst(tmp_path, "Linux")), polecenia, baza, _bez_pytania)
    assert ["loginctl", "enable-linger", "jan"] not in polecenia.wywolania
    assert baza.ustawienie(KLUCZ_LINGER) == ""


def test_linux_odmowa_lingera_daje_rade(tmp_path: Path, baza: Baza) -> None:
    odmowa = WynikPolecenia(1, "", "Access denied")
    polecenia = _udawane(LINUX_OK[0], (("loginctl", "enable-linger", "jan"), odmowa))
    with pytest.raises(BladInstalacji, match="sudo loginctl enable-linger jan"):
        zainstaluj(_z_haslem(_kontekst(tmp_path, "Linux")), polecenia, baza, _bez_pytania)


def test_linux_znaki_specjalne_w_jednostce(tmp_path: Path) -> None:
    kontekst = _kontekst(tmp_path, "Linux", program=['/opt/my "py"/python 100%', "-m", "x"])
    assert 'ExecStart="/opt/my \\"py\\"/python 100%%"' in tresc_jednostki(kontekst)


def test_linux_odinstaluj_cofa_wszystko_poza_danymi(tmp_path: Path, baza: Baza) -> None:
    """Odinstalowanie zatrzymuje usługę, kasuje jednostkę i linger; baza z hasłem zostaje."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Linux"))
    zainstaluj(kontekst, _udawane(*LINUX_OK), baza, _bez_pytania)
    polecenia = _udawane((("loginctl", "disable-linger", "jan"), OK))
    odinstaluj(kontekst, polecenia, baza)
    assert polecenia.wywolania == [
        ["systemctl", "--user", "disable", "--now", "pulsator.service"],
        ["systemctl", "--user", "daemon-reload"],
        ["loginctl", "disable-linger", "jan"],
    ]
    assert not (tmp_path / "dom" / ".config" / "systemd" / "user" / "pulsator.service").exists()
    assert baza.sciezka.exists()
    assert ma_haslo(sciezka_ustawien(kontekst.dane))
    assert baza.ustawienie(KLUCZ_LINGER) == ""


def test_linux_odinstaluj_zostawia_cudzy_linger(tmp_path: Path, baza: Baza) -> None:
    polecenia = _udawane()
    odinstaluj(_kontekst(tmp_path, "Linux"), polecenia, baza)
    assert all(w[0] != "loginctl" for w in polecenia.wywolania)


def test_linux_ponowna_instalacja_restartuje_dzialajacy_panel(tmp_path: Path, baza: Baza) -> None:
    """S34: ponowna instalacja na Linuksie podmienia jednostkę, restartuje panel i zostawia dane."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Linux"))
    zainstaluj(kontekst, _udawane(*LINUX_OK), baza, _bez_pytania)
    nowy_program = ["/home/jan/.local/share/uv/tools/pulsator-2/bin/python", "-m", "pulsator"]
    nowy = _kontekst(tmp_path, "Linux", program=nowy_program)
    linger_jest = (LINUX_OK[0][0], WynikPolecenia(0, "yes\n", ""))
    polecenia = _udawane(*LINUX_OK[2:], linger_jest)
    zainstaluj(nowy, polecenia, baza, _bez_pytania)
    assert polecenia.wywolania == [
        list(LINUX_OK[0][0]),
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "pulsator.service"],
        ["systemctl", "--user", "restart", "pulsator.service"],
    ]
    plik = tmp_path / "dom" / ".config" / "systemd" / "user" / "pulsator.service"
    assert nowy_program[0] in plik.read_text(encoding="utf-8")
    assert ma_haslo(sciezka_ustawien(kontekst.dane))
    assert baza.sciezka.exists()


def test_nieznany_system(tmp_path: Path, baza: Baza) -> None:
    with pytest.raises(BladInstalacji, match="nie jest obsługiwany"):
        zainstaluj(_z_haslem(_kontekst(tmp_path, "Plan9")), _udawane(), baza, _bez_pytania)
