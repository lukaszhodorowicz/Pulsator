"""Test README: polecenia instalacji i aktualizacji (S34), rozdział »Wiele komputerów« (S38)."""

from pathlib import Path

ADRES = "git+https://github.com/lukaszhodorowicz/Pulsator"
README = Path(__file__).resolve().parent.parent / "README.pl.md"


def test_readme_bez_wypelniacza_adresu() -> None:
    """S34: README nie zawiera wypełniacza WLASCICIEL zamiast adresu repozytorium."""
    assert "WLASCICIEL" not in README.read_text(encoding="utf-8")


def test_readme_polecenia_instalacji_z_adresem_repozytorium() -> None:
    """S34: polecenia instalacji uv i pipx wskazują repozytorium lukaszhodorowicz/Pulsator."""
    tekst = README.read_text(encoding="utf-8")
    assert f"uv tool install {ADRES} && pulsator zainstaluj" in tekst
    assert f"pipx install {ADRES} && pulsator zainstaluj" in tekst


def test_readme_sekcja_aktualizacja_z_oboma_poleceniami() -> None:
    """S34: sekcja Aktualizacja stoi między Instalacją a Odinstalowaniem i ma oba polecenia."""
    tekst = README.read_text(encoding="utf-8")
    instalacja = tekst.index("## Instalacja")
    aktualizacja = tekst.index("## Aktualizacja")
    odinstalowanie = tekst.index("## Odinstalowanie")
    assert instalacja < aktualizacja < odinstalowanie
    sekcja = tekst[aktualizacja:odinstalowanie]
    assert "uv tool upgrade pulsator && pulsator zainstaluj" in sekcja
    assert "pipx upgrade pulsator && pulsator zainstaluj" in sekcja


def test_readme_rozdzial_wiele_komputerow_z_wymaganiem_klucza_ssh() -> None:
    """S38: rozdział »Wiele komputerów« podaje polecenia i wymaganie SSH kluczem bez hasła."""
    tekst = README.read_text(encoding="utf-8")
    poczatek = tekst.index("## Wiele komputerów")
    sekcja = tekst[poczatek : tekst.index("## Odinstalowanie")]
    assert "kluczem SSH, bez pytania o hasło" in sekcja
    for polecenie in (
        "pulsator komputer dodaj <adres> [--nazwa NAZWA]",
        "pulsator komputer lista",
        "pulsator komputer zaktualizuj <nazwa>",
        "pulsator komputer usun <nazwa> [--odinstaluj]",
    ):
        assert polecenie in sekcja


README_EN = README.parent / "README.md"


def test_readme_angielski_z_angielskimi_poleceniami() -> None:
    """README.md po angielsku: instalacja, aktualizacja i komputery angielskimi nazwami poleceń."""
    tekst = README_EN.read_text(encoding="utf-8")
    assert f"uv tool install {ADRES} && pulsator install" in tekst
    assert f"pipx install {ADRES} && pulsator install" in tekst
    assert "uv tool upgrade pulsator && pulsator install" in tekst
    for polecenie in (
        "pulsator computer add <address> [--name NAME]",
        "pulsator computer list",
        "pulsator computer update <name>",
        "pulsator computer remove <name> [--uninstall]",
    ):
        assert polecenie in tekst


def test_readme_przelacznik_jezyka_w_obu_plikach() -> None:
    """Oba README zaczynają się przełącznikiem języka."""
    linia = "[English](README.md) · [Polski](README.pl.md)"
    assert linia in README_EN.read_text(encoding="utf-8")
    assert linia in README.read_text(encoding="utf-8")
