"""Test README: polecenie instalacji ma prawdziwy adres repozytorium Pulsatora (S34)."""

from pathlib import Path

ADRES = "git+https://github.com/lukaszhodorowicz/Pulsator"
README = Path(__file__).resolve().parent.parent / "README.md"


def test_readme_bez_wypelniacza_adresu() -> None:
    """S34: README nie zawiera wypełniacza WLASCICIEL zamiast adresu repozytorium."""
    assert "WLASCICIEL" not in README.read_text(encoding="utf-8")


def test_readme_polecenia_instalacji_z_adresem_repozytorium() -> None:
    """S34: polecenia instalacji uv i pipx wskazują repozytorium lukaszhodorowicz/Pulsator."""
    tekst = README.read_text(encoding="utf-8")
    assert f"uv tool install {ADRES} && pulsator zainstaluj" in tekst
    assert f"pipx install {ADRES} && pulsator zainstaluj" in tekst
