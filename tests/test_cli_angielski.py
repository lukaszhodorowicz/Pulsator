"""Testy angielskich nazw poleceń, flag i czynności CLI oraz pomocy w wybranym języku."""

import re
import subprocess
import sys

import pytest

from pulsator import cli
from pulsator.cli_nazwy import CZYNNOSCI, CZYNNOSCI_KOMPUTERA, FLAGI, POLECENIA
from pulsator.cli_parser import rozbierz

POLSKIE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")

# Para: wywołanie z polskimi nazwami i to samo z angielskimi.
PARY: list[tuple[list[str], list[str]]] = [
    (["zainstaluj"], ["install"]),
    (
        ["zainstaluj", "--zdalny", "--jezyk", "en", "--host", "h", "--port", "1"],
        ["install", "--remote", "--lang", "en", "--host", "h", "--port", "1"],
    ),
    (["odinstaluj"], ["uninstall"]),
    (["haslo"], ["password"]),
    (["zbieraj"], ["collect"]),
    (["uruchom", "a1"], ["run", "a1"]),
    (["uruchom", "a1", "--limit-min", "5"], ["run", "a1", "--timeout-min", "5"]),
    (["stan", "--json"], ["status", "--json"]),
    (["automat", "a1"], ["job", "a1"]),
    (
        ["automat", "a1", "--limit", "3", "--pomin", "2"],
        ["job", "a1", "--limit", "3", "--skip", "2"],
    ),
    (["akcja", "a1", "grupa", "--grupa", "Kopie"], ["action", "a1", "group", "--group", "Kopie"]),
    *[(["akcja", "a1", pl], ["action", "a1", en]) for pl, en in CZYNNOSCI.items()],
    (["akcja-wszystkie", "sledz", "--json"], ["action-all", "track", "--json"]),
    (["skille"], ["skills"]),
    (["nowy", "--json"], ["new", "--json"]),
    (["komputer", "dodaj", "vps"], ["computer", "add", "vps"]),
    (["komputer", "dodaj", "vps", "--nazwa", "S"], ["computer", "add", "vps", "--name", "S"]),
    (["komputer", "lista"], ["computer", "list"]),
    (["komputer", "zaktualizuj", "S"], ["computer", "update", "S"]),
    (["komputer", "usun", "S"], ["computer", "remove", "S"]),
    (["komputer", "usun", "S", "--odinstaluj"], ["computer", "remove", "S", "--uninstall"]),
]


def test_pary_obejmuja_wszystkie_angielskie_nazwy() -> None:
    """Każda angielska nazwa polecenia, podpolecenia, flagi i czynności ma parę w teście."""
    angielskie = {a for _, en in PARY for a in en}
    wszystkie = {*POLECENIA.values(), *CZYNNOSCI_KOMPUTERA.values(), *FLAGI.values()}
    assert wszystkie - angielskie == set()
    czynnosci = {en[2] for pl, en in PARY if pl[0] == "akcja"}
    assert set(CZYNNOSCI.values()) <= czynnosci


@pytest.mark.parametrize("jezyk", ["pl", "en"])
@pytest.mark.parametrize(("pl", "en"), PARY, ids=[" ".join(en) for _, en in PARY])
def test_angielska_nazwa_daje_to_samo_wywolanie(
    monkeypatch: pytest.MonkeyPatch, jezyk: str, pl: list[str], en: list[str]
) -> None:
    """Niezależnie od języka pomocy angielskie nazwy dają te same argumenty co polskie."""
    monkeypatch.setenv("PULSATOR_LANG", jezyk)
    assert vars(rozbierz(en)[1]) == vars(rozbierz(pl)[1])


def test_polskie_nazwy_daja_polskie_wartosci() -> None:
    """Po rozbiorze polecenie i czynności mają polskie nazwy, jak przed zmianą."""
    arg = rozbierz(["action", "a1", "track", "--group", "G"])[1]
    assert (arg.polecenie, arg.czynnosc, arg.grupa) == ("akcja", "sledz", "G")
    arg = rozbierz(["computer", "remove", "S", "--uninstall"])[1]
    assert (arg.polecenie, arg.czynnosc_komputera, arg.odinstaluj) == ("komputer", "usun", True)
    arg = rozbierz(["run", "a1", "--timeout-min", "2"])[1]
    assert (arg.polecenie, arg.limit_min) == ("uruchom", 2.0)


def _pomoc(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *a: str) -> str:
    with pytest.raises(SystemExit) as wyjscie:
        cli.main([*a, "--help"])
    assert wyjscie.value.code == 0
    return capsys.readouterr().out


PODPOLECENIA = [
    ["panel"],
    *[[pl] for pl in POLECENIA],
    *[["komputer", pl] for pl in CZYNNOSCI_KOMPUTERA],
]


def test_pomoc_po_angielsku_bez_polskich_znakow_jako_polecenie() -> None:
    wynik = subprocess.run(
        [sys.executable, "-m", "pulsator", "--help"],
        capture_output=True,
        text=True,
        check=False,
        env={"PULSATOR_LANG": "en", "PATH": "/usr/bin:/bin"},
    )
    assert wynik.returncode == 0
    assert POLSKIE.findall(wynik.stdout) == []
    assert "install (zainstaluj)" in wynik.stdout
    assert "usage: pulsator" in wynik.stdout


@pytest.mark.parametrize("polecenie", PODPOLECENIA, ids=" ".join)
def test_pomoc_podpolecenia_po_angielsku(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], polecenie: list[str]
) -> None:
    """Pomoc każdego podpolecenia po angielsku: bez polskich znaków, angielska nazwa pierwsza."""
    monkeypatch.setenv("PULSATOR_LANG", "en")
    tekst = _pomoc(monkeypatch, capsys, *polecenie)
    assert POLSKIE.findall(tekst) == []
    angielskie = [POLECENIA.get(polecenie[0], polecenie[0])]
    if len(polecenie) == 2:
        angielskie.append(CZYNNOSCI_KOMPUTERA[polecenie[1]])
    assert tekst.startswith("usage: pulsator " + " ".join(angielskie))


def test_pomoc_po_angielsku_pokazuje_angielskie_flagi_pierwsze(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PULSATOR_LANG", "en")
    assert "--remote, --zdalny" in _pomoc(monkeypatch, capsys, "install")
    assert "--name NAME, --nazwa NAME" in _pomoc(monkeypatch, capsys, "computer", "add")


def test_pomoc_po_polsku(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    glowna = _pomoc(monkeypatch, capsys)
    assert "Monitor automatów w tle" in glowna
    assert "zainstaluj (install)" in glowna
    assert glowna.startswith("użycie: pulsator")
    assert "wypisuje tę pomoc i kończy" in glowna
    instalacja = _pomoc(monkeypatch, capsys, "zainstaluj")
    assert "zakłada usługę panelu" in instalacja
    assert "--zdalny, --remote" in instalacja
    komputer = _pomoc(monkeypatch, capsys, "komputer", "usun")
    assert "wypisuje komputer z listy" in komputer


@pytest.mark.parametrize(
    ("jezyk", "tekst"), [("pl", "wymagane podpolecenie"), ("en", "a subcommand is required")]
)
def test_brak_podpolecenia_w_wybranym_jezyku(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], jezyk: str, tekst: str
) -> None:
    monkeypatch.setenv("PULSATOR_LANG", jezyk)
    with pytest.raises(SystemExit):
        cli.main([])
    assert tekst in capsys.readouterr().err
