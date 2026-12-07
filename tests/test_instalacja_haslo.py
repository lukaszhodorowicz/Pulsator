"""Testy hasła panelu przy instalacji i połączenia instalacji z bramką panelu (S32, S33, S34)."""

from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from pulsator import cli
from pulsator.baza import Baza
from pulsator.dostep import (
    DOMYSLNY_PORT,
    haslo_pasuje,
    ma_haslo,
    sciezka_ustawien,
    ustaw_haslo,
    wczytaj_ustawienia,
)
from pulsator.instalacja import BladInstalacji, pytaj_o_haslo, zainstaluj
from pulsator.instalacja.linux import KLUCZ_LINGER
from tests.test_instalacja import LINUX_OK, OK, UdawanaUsluga, _kontekst, _udawane


def _odpowiedzi(*teksty: str):  # noqa: ANN202
    kolejka = list(teksty)
    pytania: list[str] = []

    def pytaj(pytanie: str) -> str:
        pytania.append(pytanie)
        return kolejka.pop(0)

    return pytaj, pytania


def test_instalacja_pyta_o_haslo_gdy_go_nie_ma(tmp_path: Path, baza: Baza) -> None:
    """S33: bez hasła panel nie ruszy; instalacja zapisuje skrót w ustawienia.json."""
    kontekst = _kontekst(tmp_path, "Linux")
    pytaj, pytania = _odpowiedzi("tajne-haslo", "tajne-haslo")
    zainstaluj(kontekst, _udawane(*LINUX_OK), baza, pytaj)
    assert pytania == ["Nowe hasło panelu: ", "Powtórz hasło: "]
    plik = sciezka_ustawien(kontekst.dane)
    assert plik.exists()
    assert "tajne-haslo" not in plik.read_text(encoding="utf-8")
    assert haslo_pasuje("tajne-haslo", wczytaj_ustawienia(plik)["haslo_skrot"])


def test_instalacja_nie_pyta_gdy_haslo_jest(tmp_path: Path, baza: Baza) -> None:
    kontekst = _kontekst(tmp_path, "Linux")
    plik = sciezka_ustawien(kontekst.dane)
    ustaw_haslo("stare-haslo-1", plik)
    pytaj, pytania = _odpowiedzi()
    zainstaluj(kontekst, _udawane(*LINUX_OK), baza, pytaj)
    assert pytania == []
    assert haslo_pasuje("stare-haslo-1", wczytaj_ustawienia(plik)["haslo_skrot"])


def test_puste_krotkie_i_niezgodne_haslo_pyta_ponownie(
    capsys: pytest.CaptureFixture[str],
) -> None:
    pytaj, _ = _odpowiedzi(
        "", "krotkie", "haslo-pierwsze", "inne-haslo-2", "dobre-haslo", "dobre-haslo"
    )
    assert pytaj_o_haslo(pytaj, proby=4) == "dobre-haslo"
    blad = capsys.readouterr().err
    assert "nie może być puste" in blad
    assert "co najmniej 8 znaków" in blad
    assert "różnią" in blad


def test_bez_hasla_nie_zaklada_uslugi(tmp_path: Path, baza: Baza) -> None:
    kontekst = _kontekst(tmp_path, "Linux")
    pytaj, _ = _odpowiedzi("", "", "")
    polecenia = _udawane(*LINUX_OK)
    with pytest.raises(BladInstalacji, match="hasła"):
        zainstaluj(kontekst, polecenia, baza, pytaj)
    assert polecenia.wywolania == []
    assert not ma_haslo(sciezka_ustawien(kontekst.dane))


def _cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza, *wyniki):  # noqa: ANN001, ANN202
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    dane = tmp_path / "xdg" / "pulsator"
    polecenia = UdawanaUsluga(baza.sciezka, *wyniki)
    monkeypatch.setattr(cli, "czekaj", lambda _s: None)
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(
        cli,
        "kontekst_instalacji",
        lambda *a: _kontekst(tmp_path, "Linux", dane=dane, port=a[1] if a else DOMYSLNY_PORT),
    )
    monkeypatch.setattr(cli, "pytaj_o_haslo", _odpowiedzi("tajne-haslo", "tajne-haslo")[0])
    return polecenia


def test_pulsator_zainstaluj_jednym_poleceniem(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S34: `pulsator zainstaluj` zakłada usługę panelu i podaje adres."""
    polecenia = _cli(monkeypatch, tmp_path, baza, *LINUX_OK)
    assert cli.main(["zainstaluj", "--port", "9000"]) == 0
    assert ["systemctl", "--user", "enable", "pulsator.service"] in polecenia.wywolania
    assert ":9000" in capsys.readouterr().out
    jednostka = tmp_path / "dom" / ".config" / "systemd" / "user" / "pulsator.service"
    assert '"--port" "9000"' in jednostka.read_text(encoding="utf-8")
    assert ma_haslo()


def test_pulsator_zainstaluj_blad_konczy_kodem_1(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _cli(monkeypatch, tmp_path, baza)
    assert cli.main(["zainstaluj"]) == 1
    assert "enable-linger" in capsys.readouterr().err


def test_pulsator_odinstaluj(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _cli(monkeypatch, tmp_path, baza, *LINUX_OK, (("loginctl", "disable-linger", "ola"), OK))
    assert cli.main(["zainstaluj"]) == 0
    assert cli.main(["odinstaluj"]) == 0
    assert "dane i hasło zostały" in capsys.readouterr().out
    assert ma_haslo()
    assert baza.ustawienie(KLUCZ_LINGER) == ""


def test_S32_S33_S34_po_zainstaluj_panel_startuje_i_przyjmuje_haslo(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
) -> None:
    """S32, S33, S34: hasło z `pulsator zainstaluj` uruchamia panel na 8790 i wpuszcza do panelu."""
    _cli(monkeypatch, tmp_path, baza, *LINUX_OK)
    assert cli.main(["zainstaluj"]) == 0
    jednostka = tmp_path / "dom" / ".config" / "systemd" / "user" / "pulsator.service"
    tresc = jednostka.read_text(encoding="utf-8")
    assert '"--host" "0.0.0.0" "--port" "8790"' in tresc

    wywolania: list[dict[str, Any]] = []

    def udawany_serwer(aplikacja: Any, **opcje: Any) -> None:
        wywolania.append({"aplikacja": aplikacja, **opcje})

    monkeypatch.setattr(cli, "uruchom_serwer", udawany_serwer)
    assert cli.main(["panel"]) == 0
    assert len(wywolania) == 1
    assert wywolania[0]["host"] == "0.0.0.0"
    assert wywolania[0]["port"] == 8790

    klient = TestClient(wywolania[0]["aplikacja"])
    assert klient.get("/api/stan").status_code == 401
    assert klient.post("/logowanie", data={"haslo": "zle-haslo-99"}).status_code == 401
    odp = klient.post("/logowanie", data={"haslo": "tajne-haslo"}, follow_redirects=False)
    assert odp.status_code == 303
    assert odp.headers["location"] == "/"
    assert klient.get("/api/stan").status_code == 200


def test_pulsator_haslo_zmienia_haslo_z_instalacji(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
) -> None:
    """`pulsator haslo` i `pulsator zainstaluj` korzystają z tego samego pliku ustawień."""
    _cli(monkeypatch, tmp_path, baza, *LINUX_OK)
    assert cli.main(["zainstaluj"]) == 0
    assert haslo_pasuje("tajne-haslo", wczytaj_ustawienia()["haslo_skrot"])

    kolejne = iter(["nowe-haslo-2", "nowe-haslo-2"])
    monkeypatch.setattr(cli, "pobierz_haslo", lambda _: next(kolejne))
    assert cli.main(["haslo"]) == 0
    assert haslo_pasuje("nowe-haslo-2", wczytaj_ustawienia()["haslo_skrot"])
    assert not haslo_pasuje("tajne-haslo", wczytaj_ustawienia()["haslo_skrot"])
