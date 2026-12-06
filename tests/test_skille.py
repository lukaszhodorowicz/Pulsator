"""Testy wykrywania skilli z ~/.claude/skills i z wtyczek Claude Code oraz GET /api/skille (S24)."""

import json
from pathlib import Path

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.panel import utworz_aplikacje
from pulsator.skille import wykryj_skille
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj


def _zapisz_skill(katalog: Path, tresc: str) -> Path:
    katalog.mkdir(parents=True, exist_ok=True)
    plik = katalog / "SKILL.md"
    plik.write_text(tresc, encoding="utf-8")
    return plik


def test_S24_skille_uzytkownika_z_naglowka(tmp_path: Path) -> None:
    """S24: czyta nazwę i opis z nagłówka plików ~/.claude/skills/*/SKILL.md."""
    _zapisz_skill(
        tmp_path / "skills" / "inbox",
        "---\nname: inbox\ndescription: Przegląd poczty i wiadomości.\n---\n\n# Inbox\n",
    )
    _zapisz_skill(
        tmp_path / "skills" / "cashflow",
        '---\nname: "cashflow"\ndescription: "Rozliczenie: banki i faktury"\n---\n',
    )
    skille = wykryj_skille(tmp_path)
    assert [(s.nazwa, s.opis) for s in skille] == [
        ("cashflow", "Rozliczenie: banki i faktury"),
        ("inbox", "Przegląd poczty i wiadomości."),
    ]


def test_S24_wieloliniowy_opis_yaml_i_brak_nazwy(tmp_path: Path) -> None:
    """S24: obsługuje wieloliniowy opis YAML (> i |) oraz domyślną nazwę z katalogu."""
    _zapisz_skill(
        tmp_path / "skills" / "seo-plan",
        "---\nname: seo-plan\ndescription: >\n  Planuje artykuły\n  na podstawie fraz.\n---\n",
    )
    _zapisz_skill(
        tmp_path / "skills" / "doc-skill",
        "---\nname: doc-skill\ndescription: |-\n  Pierwsza linia.\n  Druga linia.\n---\n",
    )
    _zapisz_skill(
        tmp_path / "skills" / "bez-nazwy",
        "---\ndescription: 'Tylko opis'\n---\n",
    )
    mapa = {s.nazwa: s.opis for s in wykryj_skille(tmp_path)}
    assert mapa["seo-plan"] == "Planuje artykuły na podstawie fraz."
    assert mapa["doc-skill"] == "Pierwsza linia. Druga linia."
    assert mapa["bez-nazwy"] == "Tylko opis"


def test_S24_dowiazania_symboliczne_i_pomijanie_ukrytych(tmp_path: Path) -> None:
    """S24: podąża za dowiązaniami katalogów w skills/ i pomija ukryte katalogi jak .trash."""
    cel = tmp_path / "zewnetrzny" / "moj-skill"
    _zapisz_skill(cel, "---\nname: moj-skill\ndescription: Z dowiązania.\n---\n")
    (tmp_path / "skills").mkdir()
    (tmp_path / "skills" / "moj-skill").symlink_to(cel)
    (tmp_path / "skills" / "zepsuty").symlink_to(tmp_path / "nie-istnieje")
    _zapisz_skill(
        tmp_path / "skills" / ".trash" / "usuniety",
        "---\nname: usuniety\ndescription: Z kosza.\n---\n",
    )
    skille = wykryj_skille(tmp_path)
    assert [(s.nazwa, s.opis) for s in skille] == [("moj-skill", "Z dowiązania.")]


def test_S24_skille_wtyczek_z_installed_plugins_i_synced(tmp_path: Path) -> None:
    """S24: czyta wtyczki z installed_plugins.json oraz plugins/synced, pomija marketplaces."""
    wtyczka_ok = tmp_path / "plugins" / "cache" / "mp" / "przyklad-wtyczki" / "0.1.0"
    _zapisz_skill(
        wtyczka_ok / "skills" / "raport-ofert",
        "---\nname: raport-ofert\ndescription: Raport ofert pracy.\n---\n",
    )
    wtyczka_wyl = tmp_path / "plugins" / "cache" / "mp" / "wylaczona" / "1.0.0"
    _zapisz_skill(
        wtyczka_wyl / "skills" / "tajny",
        "---\nname: tajny\ndescription: Nie powinno być widać.\n---\n",
    )
    (tmp_path / "plugins" / "installed_plugins.json").write_text(
        json.dumps(
            {
                "version": 2,
                "plugins": {
                    "przyklad-wtyczki@mp": [{"scope": "user", "installPath": str(wtyczka_ok)}],
                    "wylaczona@mp": [{"scope": "user", "installPath": str(wtyczka_wyl)}],
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "settings.json").write_text(
        json.dumps({"enabledPlugins": {"przyklad-wtyczki@mp": True, "wylaczona@mp": False}}),
        encoding="utf-8",
    )
    # Synced plugin
    _zapisz_skill(
        tmp_path / "plugins" / "synced" / "koszyk" / "wtyczka-id" / "skills" / "design",
        "---\nname: frontend-design\ndescription: Projektowanie widoków.\n---\n",
    )
    # Niezainstalowany marketplace i kosz nie mogą trafić na listę
    _zapisz_skill(
        tmp_path / "plugins" / "marketplaces" / "mp" / "plugins" / "obcy" / "skills" / "x",
        "---\nname: z-marketu\ndescription: Niezainstalowany.\n---\n",
    )
    _zapisz_skill(
        tmp_path / "plugins" / ".trash" / "stary" / "skills" / "y",
        "---\nname: z-kosza\ndescription: Usunięty.\n---\n",
    )

    skille = wykryj_skille(tmp_path)
    assert [(s.nazwa, s.opis) for s in skille] == [
        ("frontend-design", "Projektowanie widoków."),
        ("raport-ofert", "Raport ofert pracy."),
    ]


def test_S24_wtyczki_cache_gdy_brak_installed_plugins(tmp_path: Path) -> None:
    """S24: gdy brak installed_plugins.json, czyta skille z plugins/cache."""
    _zapisz_skill(
        tmp_path / "plugins" / "cache" / "mp" / "telegram" / "0.0.7" / "skills" / "access",
        "---\nname: access\ndescription: Zarządzanie dostępem.\n---\n",
    )
    skille = wykryj_skille(tmp_path)
    assert [(s.nazwa, s.opis) for s in skille] == [("access", "Zarządzanie dostępem.")]


def test_S24_skill_uzytkownika_ma_pierwszenstwo_nad_wtyczka(tmp_path: Path) -> None:
    """S24: przy tej samej nazwie wygrywa skill z ~/.claude/skills."""
    _zapisz_skill(
        tmp_path / "skills" / "raport",
        "---\nname: raport\ndescription: Wersja użytkownika.\n---\n",
    )
    wtyczka = tmp_path / "plugins" / "cache" / "mp" / "p" / "1.0"
    _zapisz_skill(
        wtyczka / "skills" / "raport",
        "---\nname: raport\ndescription: Wersja z wtyczki.\n---\n",
    )
    (tmp_path / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"version": 2, "plugins": {"p@mp": [{"installPath": str(wtyczka)}]}}),
        encoding="utf-8",
    )
    skille = wykryj_skille(tmp_path)
    assert [(s.nazwa, s.opis) for s in skille] == [("raport", "Wersja użytkownika.")]


def test_S24_api_skille_zwraca_liste_skilli(baza: Baza, tmp_path: Path) -> None:
    """S24: GET /api/skille zwraca skille użytkownika i z wtyczek jako JSON."""
    _zapisz_skill(
        tmp_path / "skills" / "inbox",
        "---\nname: inbox\ndescription: Poczta codzienna.\n---\n",
    )
    wtyczka = tmp_path / "plugins" / "cache" / "mp" / "cv" / "1.0"
    _zapisz_skill(
        wtyczka / "skills" / "raport-ofert",
        "---\nname: raport-ofert\ndescription: Raport ofert.\n---\n",
    )
    (tmp_path / "plugins" / "installed_plugins.json").write_text(
        json.dumps({"version": 2, "plugins": {"cv@mp": [{"installPath": str(wtyczka)}]}}),
        encoding="utf-8",
    )
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza, zegar=StalyZegar(TERAZ), katalog_claude=tmp_path, dostep=nowy_dostep()
            )
        )
    )
    odp = klient.get("/api/skille")
    assert odp.status_code == 200
    assert odp.json() == {
        "skille": [
            {"nazwa": "inbox", "opis": "Poczta codzienna."},
            {"nazwa": "raport-ofert", "opis": "Raport ofert."},
        ]
    }


def test_api_skille_dla_pustego_katalogu(baza: Baza, tmp_path: Path) -> None:
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                katalog_claude=tmp_path / "brak",
                dostep=nowy_dostep(),
            )
        )
    )
    odp = klient.get("/api/skille")
    assert odp.status_code == 200
    assert odp.json() == {"skille": []}
