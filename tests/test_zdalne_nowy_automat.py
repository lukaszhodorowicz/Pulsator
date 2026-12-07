"""Testy CLI `skille --json` i `nowy --json` oraz zdalnych /api/skille i /api/automaty przez SSH."""

import io
import json
import platform
import stat
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator import cli
from pulsator.baza import Baza
from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.test_zdalne_api import wstaw_komputer
from tests.udawany_ssh import UdawanySsh

OBCY_CRON = "15 4 * * * /usr/local/bin/obcy.sh # Obcy\n"


def _zapisz_skill(katalog_claude: Path, nazwa: str, opis: str) -> None:
    plik = katalog_claude / "skills" / nazwa / "SKILL.md"
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_text(f"---\nname: {nazwa}\ndescription: {opis}\n---\n", encoding="utf-8")


def _przygotuj_zdalny_crontab(home: Path, poczatek: str = OBCY_CRON) -> Path:
    plik_danych = home / "crontab.txt"
    plik_danych.write_text(poczatek, encoding="utf-8")
    skrypt = home / ".local" / "bin" / "crontab"
    skrypt.parent.mkdir(parents=True, exist_ok=True)
    skrypt.write_text(
        "#!/bin/sh\n"
        f'PLIK="{plik_danych}"\n'
        'if [ "$1" = "-l" ]; then [ -f "$PLIK" ] && cat "$PLIK" && exit 0; '
        'echo "no crontab for user" >&2; exit 1\n'
        'elif [ "$1" = "-" ]; then cat > "$PLIK"\n'
        'else cp "$1" "$PLIK"; fi\n',
        encoding="utf-8",
    )
    skrypt.chmod(skrypt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return plik_danych


def _klient(
    baza: Baza, udawany_ssh: UdawanySsh, katalog_claude: Path, harmonogram: UdawanyHarmonogram
) -> TestClient:
    app = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        polecenia=udawany_ssh.polecenia,
        harmonogram=harmonogram,
        katalog_claude=katalog_claude,
        dostep=nowy_dostep(),
    )
    return zaloguj(TestClient(app))


def _podepnij_cli_nowy(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, harmonogram: UdawanyHarmonogram
) -> None:
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "zegar_systemu", lambda: StalyZegar(TERAZ))
    monkeypatch.setattr(cli, "harmonogram_systemu", lambda *_a, **_k: harmonogram)


def test_S24_cli_skille_json_rowny_api_skille_bez_hasla(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S24: `pulsator skille --json` zwraca te same skille co GET /api/skille, bez hasła."""
    home = tmp_path / "dom"
    _zapisz_skill(home / ".claude", "inbox", "Przegląd poczty.")
    _zapisz_skill(home / ".claude", "raport", "Raport dzienny.")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "brak-hasla"))

    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                katalog_claude=home / ".claude",
                dostep=nowy_dostep(),
            )
        )
    )
    dane_http = klient.get("/api/skille").json()

    assert cli.main(["skille", "--json"]) == 0
    dane_cli = json.loads(capsys.readouterr().out)
    assert dane_cli == dane_http
    assert dane_cli == {
        "skille": [
            {"nazwa": "inbox", "opis": "Przegląd poczty."},
            {"nazwa": "raport", "opis": "Raport dzienny."},
        ]
    }


def test_S25_S28_cli_nowy_json_zaklada_automat_ze_stdin(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    """S25, S28: `pulsator nowy --json` czyta stdin i zakłada automat tym samym kodem co API."""
    harmonogram = UdawanyHarmonogram()
    _podepnij_cli_nowy(monkeypatch, baza, harmonogram)
    ladunek = {
        "skill": "inbox",
        "co_ma_zrobic": "Sprawdź dwie skrzynki",
        "pora": {"tryb": "dzien", "godzina": "07:00"},
        "grupa": "Poczta",
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(ladunek)))

    assert cli.main(["nowy", "--json"]) == 0
    dane = json.loads(capsys.readouterr().out)

    assert dane["id"].startswith("pulsator:")
    assert dane["skill"] == "inbox" and dane["co_ma_zrobic"] == "Sprawdź dwie skrzynki"
    assert dane["grupa"] == "Poczta" and dane["kiedy"] == "codziennie 07:00"
    assert dane["wzor"] == "0 7 * * *" and dane["poziom_zgody"] == "auto"
    assert dane["zrodlo"] == "pulsator" and dane["stan"] == "czeka"
    assert harmonogram.wywolania == [("zapisz", dane["id"])]
    zapisany = baza.automat(dane["id"])
    assert zapisany is not None and zapisany.skill == "inbox" and zapisany.poziom_zgody == "auto"


def test_S28_cli_nowy_json_bledne_dane_i_zly_json_daja_kod_1(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    """S28: zły JSON i błędne dane w `pulsator nowy --json` dają kod 1, JSON z pl.json."""
    harmonogram = UdawanyHarmonogram()
    _podepnij_cli_nowy(monkeypatch, baza, harmonogram)

    monkeypatch.setattr(sys, "stdin", io.StringIO("{nie-json"))
    assert cli.main(["nowy", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == {"blad": napisy()["nieprawidlowe_dane"]}

    zly_poziom = {
        "skill": "inbox",
        "pora": {"tryb": "dzien", "godzina": "07:00"},
        "grupa": "Poczta",
        "poziom_zgody": "manual",
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(zly_poziom)))
    assert cli.main(["nowy", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == {"blad": napisy()["blad_poziomu_zgody"]}
    assert baza.automaty() == [] and harmonogram.wywolania == []


def test_S24_api_skille_zdalne_czyta_skille_ze_zdalnego_home(
    baza: Baza, tmp_path: Path, udawany_ssh: UdawanySsh
) -> None:
    """S24: GET /api/skille?komputer=X czyta skille ze zdalnego HOME przez SSH, nie lokalne."""
    lokalne_claude = tmp_path / "lokalne_claude"
    _zapisz_skill(lokalne_claude, "lokalny-skill", "Tylko tu.")

    home_vps, _ = udawany_ssh.dodaj_host("vps")
    _zapisz_skill(home_vps / ".claude", "zdalny-skill", "Tylko na VPS.")
    wstaw_komputer(baza, "vps", "vps")

    klient = _klient(baza, udawany_ssh, lokalne_claude, UdawanyHarmonogram())

    assert klient.get("/api/skille").json() == {
        "skille": [{"nazwa": "lokalny-skill", "opis": "Tylko tu."}]
    }
    assert klient.get(f"/api/skille?komputer={platform.node()}").json() == {
        "skille": [{"nazwa": "lokalny-skill", "opis": "Tylko tu."}]
    }
    assert udawany_ssh.wywolania() == []

    odp = klient.get("/api/skille?komputer=vps")
    assert odp.status_code == 200
    assert odp.json() == {"skille": [{"nazwa": "zdalny-skill", "opis": "Tylko na VPS."}]}
    wywolania = udawany_ssh.wywolania()
    assert len(wywolania) == 1 and wywolania[0]["adres"] == "vps"
    assert "skille --json" in wywolania[0]["polecenie"]

    brak = klient.get("/api/skille?komputer=nieznany")
    assert brak.status_code == 404 and brak.json() == {"blad": napisy()["nieznany_komputer"]}
    assert len(udawany_ssh.wywolania()) == 1


def test_S25_S28_S17_api_automaty_zdalne_dopisuje_do_zdalnego_crontaba_nie_lokalnego(
    baza: Baza, tmp_path: Path, udawany_ssh: UdawanySsh
) -> None:
    """S25, S28, S17: POST /api/automaty?komputer=X zakłada automat i wiersz crona tam, nie tu."""
    lokalny_harmonogram = UdawanyHarmonogram()
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    crontab_vps = _przygotuj_zdalny_crontab(home_vps)
    wstaw_komputer(baza, "vps", "vps")

    klient = _klient(baza, udawany_ssh, tmp_path / "claude", lokalny_harmonogram)
    odp = klient.post(
        "/api/automaty?komputer=vps",
        json={
            "skill": "zdalny-skill",
            "co_ma_zrobic": "Sprawdź logi VPS",
            "pora": {"tryb": "dzien", "godzina": "07:30"},
            "grupa": "Serwer",
        },
    )
    assert odp.status_code == 201
    dane = odp.json()
    automat_id = dane["id"]
    assert automat_id.startswith("pulsator:") and dane["skill"] == "zdalny-skill"
    assert dane["co_ma_zrobic"] == "Sprawdź logi VPS" and dane["grupa"] == "Serwer"
    assert dane["kiedy"] == "codziennie 07:30" and dane["wzor"] == "30 7 * * *"
    assert dane["poziom_zgody"] == "auto" and dane["stan"] == "czeka"

    # Nic nie zapisano lokalnie
    assert lokalny_harmonogram.wywolania == [] and baza.automaty() == []

    # Wiersz dopisany do zdalnego crontaba, a obcy wiersz pozostał bez zmian (S17)
    tresc_crontaba = crontab_vps.read_text(encoding="utf-8")
    assert OBCY_CRON.strip() in tresc_crontaba
    assert "30 7 * * *" in tresc_crontaba and f"uruchom {automat_id}" in tresc_crontaba

    # Automat zapisany w zdalnej bazie
    zdalna_baza = Baza(dane_vps / "pulsator" / "pulsator.sqlite")
    try:
        zapisany = zdalna_baza.automat(automat_id)
        assert zapisany is not None and zapisany.skill == "zdalny-skill"
        assert zapisany.grupa == "Serwer" and zapisany.poziom_zgody == "auto"
    finally:
        zdalna_baza.zamknij()

    # Migawka w głównym odświeżona od razu (GET /api/stan?komputer=vps bez kolejnego SSH)
    ile_ssh = len(udawany_ssh.wywolania())
    stan = klient.get("/api/stan?komputer=vps").json()
    assert len(udawany_ssh.wywolania()) == ile_ssh
    assert [a["id"] for a in stan["automaty"]] == [automat_id]
    assert stan["automaty"][0]["grupa"] == "Serwer"


def test_S28_api_automaty_zdalne_walidacja_400_nieznany_404_blad_ssh_502(
    baza: Baza, tmp_path: Path, udawany_ssh: UdawanySsh
) -> None:
    """S28: walidacja ze zdalnego daje 400, nieznany komputer 404, błąd SSH 502."""
    home_vps, _ = udawany_ssh.dodaj_host("vps")
    crontab_vps = _przygotuj_zdalny_crontab(home_vps)
    wstaw_komputer(baza, "vps", "vps")
    klient = _klient(baza, udawany_ssh, tmp_path / "claude", UdawanyHarmonogram())

    # Nieznany komputer -> 404 bez SSH
    assert (
        klient.post(
            "/api/automaty?komputer=nieznany",
            json={"skill": "x", "pora": {"tryb": "dzien", "godzina": "07:00"}},
        ).status_code
        == 404
    )
    assert udawany_ssh.wywolania() == []

    # Błąd walidacji na zdalnym -> 400 z komunikatem z pl.json, crontab bez zmian
    odp_zla = klient.post(
        "/api/automaty?komputer=vps",
        json={
            "skill": "zdalny-skill",
            "pora": {"tryb": "dzien", "godzina": "07:00"},
            "poziom_zgody": "manual",
        },
    )
    assert odp_zla.status_code == 400
    assert odp_zla.json() == {"blad": napisy()["blad_poziomu_zgody"]}
    assert crontab_vps.read_text(encoding="utf-8") == OBCY_CRON

    # Błąd SSH -> 502 dla skilli i dla nowego automatu
    skrypt = home_vps / ".local" / "bin" / "pulsator"
    skrypt.write_text("#!/bin/sh\necho 'Permission denied' >&2\nexit 255\n", encoding="utf-8")
    skrypt.chmod(skrypt.stat().st_mode | stat.S_IXUSR)

    odp_skille = klient.get("/api/skille?komputer=vps")
    assert odp_skille.status_code == 502
    assert "Permission denied" in odp_skille.json()["blad"]

    odp_nowy = klient.post(
        "/api/automaty?komputer=vps",
        json={"skill": "zdalny-skill", "pora": {"tryb": "dzien", "godzina": "07:00"}},
    )
    assert odp_nowy.status_code == 502
    assert "Permission denied" in odp_nowy.json()["blad"]
