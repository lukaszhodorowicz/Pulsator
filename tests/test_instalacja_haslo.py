"""Testy hasła panelu przy instalacji i poleceń pulsator zainstaluj/odinstaluj (S33, S34)."""

from pathlib import Path

import pytest

from pulsator import cli, haslo
from pulsator.baza import Baza
from pulsator.haslo import KLUCZ_HASLA, ma_haslo, skrot_hasla, zgodne_haslo
from pulsator.instalacja import BladInstalacji, pytaj_o_haslo, zainstaluj
from pulsator.instalacja.linux import KLUCZ_LINGER
from tests.test_instalacja import LINUX_OK, OK, _kontekst, _udawane


@pytest.fixture(autouse=True)
def szybki_skrot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(haslo, "POWTORZENIA", 1000)


def _odpowiedzi(*teksty: str):  # noqa: ANN202
    kolejka = list(teksty)
    pytania: list[str] = []

    def pytaj(pytanie: str) -> str:
        pytania.append(pytanie)
        return kolejka.pop(0)

    return pytaj, pytania


def test_skrot_hasla_bez_jawnego_hasla() -> None:
    zapis = skrot_hasla("tajne", 1000)
    assert "tajne" not in zapis
    assert zgodne_haslo(zapis, "tajne")
    assert not zgodne_haslo(zapis, "inne")
    assert not zgodne_haslo("zepsuty", "tajne")
    assert skrot_hasla("tajne", 1000) != zapis, "każdy zapis ma własną sól"


def test_instalacja_pyta_o_haslo_gdy_go_nie_ma(tmp_path: Path, baza: Baza) -> None:
    """S33: bez hasła panel nie ruszy; instalacja pyta o nie przed założeniem usługi."""
    pytaj, pytania = _odpowiedzi("tajne", "tajne")
    zainstaluj(_kontekst(tmp_path, "Linux"), _udawane(*LINUX_OK), baza, pytaj)
    assert pytania == ["Nowe hasło panelu: ", "Powtórz hasło: "]
    assert zgodne_haslo(baza.ustawienie(KLUCZ_HASLA), "tajne")


def test_instalacja_nie_pyta_gdy_haslo_jest(tmp_path: Path, baza: Baza) -> None:
    haslo.zapisz_haslo(baza, "stare")
    pytaj, pytania = _odpowiedzi()
    zainstaluj(_kontekst(tmp_path, "Linux"), _udawane(*LINUX_OK), baza, pytaj)
    assert pytania == []
    assert zgodne_haslo(baza.ustawienie(KLUCZ_HASLA), "stare")


def test_puste_i_niezgodne_haslo_pyta_ponownie(capsys: pytest.CaptureFixture[str]) -> None:
    pytaj, _ = _odpowiedzi("", "a", "b", "dobre", "dobre")
    assert pytaj_o_haslo(pytaj) == "dobre"
    blad = capsys.readouterr().err
    assert "nie może być puste" in blad and "różnią" in blad


def test_bez_hasla_nie_zaklada_uslugi(tmp_path: Path, baza: Baza) -> None:
    pytaj, _ = _odpowiedzi("", "", "")
    polecenia = _udawane(*LINUX_OK)
    with pytest.raises(BladInstalacji, match="hasła"):
        zainstaluj(_kontekst(tmp_path, "Linux"), polecenia, baza, pytaj)
    assert polecenia.wywolania == []
    assert not ma_haslo(baza)


def _cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza, *wyniki):  # noqa: ANN001, ANN202
    polecenia = _udawane(*wyniki)
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(
        cli,
        "kontekst_instalacji",
        lambda *a: _kontekst(tmp_path, "Linux", port=a[1] if a else 8765),
    )
    monkeypatch.setattr(cli, "pytaj_o_haslo", _odpowiedzi("tajne", "tajne")[0])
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
    assert ma_haslo(baza)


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
    assert ma_haslo(baza)
    assert baza.ustawienie(KLUCZ_LINGER) == ""
