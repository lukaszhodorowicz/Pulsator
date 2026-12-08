"""Testy ustalania wersji Pulsatora: metadane instalacji z gita, git rev-parse i brak obu."""

import json
from datetime import UTC
from pathlib import Path

from pulsator.napisy import napisy
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.wersja import Wersja, adres_commita, opis_wersji, pasek_html, ustal_wersje

COMMIT = "936404c0123456789abcdef0123456789abcdef0"
# Domena hosta git z osobna, żeby adresy repozytorium (git@…) nie wyglądały jak e-mail.
GITHUB = "@github.com"


class UdawaneMetadane:
    """Udawana dystrybucja z numerem wersji i plikami metadanych (np. direct_url.json)."""

    def __init__(self, pliki: dict[str, str], version: str = "0.1.0") -> None:
        self.pliki = pliki
        self.version = version

    def read_text(self, filename: str) -> str | None:
        return self.pliki.get(filename)


def _z_gita(url: str = "https://github.com/lukaszhodorowicz/Pulsator") -> UdawaneMetadane:
    dane = {"url": url, "vcs_info": {"vcs": "git", "commit_id": COMMIT}}
    return UdawaneMetadane({"direct_url.json": json.dumps(dane)})


def test_wersja_z_metadanych_instalacji_z_gita(tmp_path: Path) -> None:
    """Instalacja uv tool install git+…: commit z vcs_info, bez wołania gita."""
    polecenia = UdawanePolecenia()
    w = ustal_wersje(polecenia, lambda: _z_gita(), tmp_path)
    assert w == Wersja(
        numer="0.1.0",
        commit="936404c",
        data=None,
        adres=f"https://github.com/lukaszhodorowicz/Pulsator/commit/{COMMIT}",
    )
    assert polecenia.wywolania == []


def test_wersja_z_git_rev_parse_przy_instalacji_z_katalogu(tmp_path: Path) -> None:
    """Instalacja z katalogu: commit i data z gita w katalogu z direct_url.json."""
    dane = {"url": tmp_path.as_uri(), "dir_info": {"editable": True}}
    metadane = UdawaneMetadane({"direct_url.json": json.dumps(dane)})
    k = str(tmp_path)
    polecenia = UdawanePolecenia(
        {
            ("git", "-C", k, "rev-parse", "HEAD"): WynikPolecenia(0, COMMIT + "\n", ""),
            ("git", "-C", k, "show", "-s", "--format=%cI", "HEAD"): WynikPolecenia(
                0, "2026-12-06T19:32:40+01:00\n", ""
            ),
        }
    )
    w = ustal_wersje(polecenia, lambda: metadane, Path("/nie/tutaj"))
    assert w == Wersja("0.1.0", "936404c", "2026-12-06T19:32:40+01:00", None)


def test_wersja_z_katalogu_kodu_bez_metadanych(tmp_path: Path) -> None:
    """Kod wprost z klonu (katalog z .git), bez metadanych: git rev-parse w katalogu kodu."""
    (tmp_path / ".git").mkdir()
    k = str(tmp_path)
    polecenia = UdawanePolecenia(
        {("git", "-C", k, "rev-parse", "HEAD"): WynikPolecenia(0, COMMIT, "")}
    )
    w = ustal_wersje(polecenia, lambda: None, tmp_path)
    assert (w.commit, w.data) == ("936404c", None)


def test_wersja_bez_metadanych_gita_i_bez_repozytorium(tmp_path: Path) -> None:
    """Ani vcs_info, ani repozytorium w katalogu kodu: commit nieznany, git nie pada."""
    polecenia = UdawanePolecenia()
    w = ustal_wersje(polecenia, lambda: UdawaneMetadane({}), tmp_path)
    assert w == Wersja("0.1.0", None, None, None)
    assert polecenia.wywolania == []
    assert napisy()["wersja_commit_nieznany"] in opis_wersji(w)


def test_wersja_gdy_git_odmawia(tmp_path: Path) -> None:
    """Katalog z instalacji bez repozytorium (git kod 128): commit nieznany."""
    dane = {"url": tmp_path.as_uri(), "dir_info": {}}
    metadane = UdawaneMetadane({"direct_url.json": json.dumps(dane)})
    polecenia = UdawanePolecenia(
        {("git", "-C", str(tmp_path), "rev-parse", "HEAD"): WynikPolecenia(128, "", "fatal")}
    )
    assert ustal_wersje(polecenia, lambda: metadane, tmp_path).commit is None


def test_zepsute_direct_url_nie_wywraca_wersji(tmp_path: Path) -> None:
    w = ustal_wersje(
        UdawanePolecenia(), lambda: UdawaneMetadane({"direct_url.json": "{zle"}), tmp_path
    )
    assert w.commit is None


def test_adres_commita_z_roznych_zapisow_repozytorium() -> None:
    oczekiwany = f"https://github.com/lukaszhodorowicz/Pulsator/commit/{COMMIT}"
    for url in (
        "https://github.com/lukaszhodorowicz/Pulsator",
        "https://github.com/lukaszhodorowicz/Pulsator.git",
        f"git+https://token{GITHUB}/lukaszhodorowicz/Pulsator.git/",
        f"git{GITHUB}:lukaszhodorowicz/Pulsator.git",
        f"ssh://git{GITHUB}/lukaszhodorowicz/Pulsator",
    ):
        assert adres_commita(url, COMMIT) == oczekiwany, url
    assert adres_commita(None, COMMIT) is None
    assert adres_commita("file:///home/u/pulsator", COMMIT) is None


def test_opis_wersji_jak_w_pasku_panelu() -> None:
    """Ten sam napis dla pulsator --version: numer · commit · z dzień.miesiąc godzina."""
    w = Wersja("0.1.0", "936404c", "2026-12-06T18:32:40+00:00", None)
    assert opis_wersji(w, UTC) == "Pulsator 0.1.0 · 936404c · z 6.12 18:32"
    assert opis_wersji(Wersja("0.1.0", "936404c", None, None)) == "Pulsator 0.1.0 · 936404c"


def test_pasek_html_ma_odnosnik_do_commita() -> None:
    w = Wersja("0.1.0", "936404c", None, "https://github.com/s/P/commit/936404c0")
    html = pasek_html(w)
    assert '<a href="https://github.com/s/P/commit/936404c0"' in html
    assert ">936404c</a>" in html
    assert "<a" not in pasek_html(Wersja("0.1.0", "936404c", None, None))
