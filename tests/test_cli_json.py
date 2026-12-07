"""Testy poleceń JSON w CLI (stan, automat, akcja, --version --json) i spójności z API panelu."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator import cli
from pulsator.baza import Baza
from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.model import Automat, Przebieg
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.sterowanie import Sterownik, SterownikPulsatora
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, TESTOWA_WERSJA, nowy_dostep, zaloguj


def _przygotuj_baze(baza: Baza) -> None:
    baza.zapisz_automat(
        Automat(
            id="cron:kopia",
            maszyna="laptop",
            zrodlo="cron",
            nazwa="Kopia zapasowa",
            polecenie="/usr/local/bin/kopia.sh",
            harmonogram_slowami="codziennie 03:00",
            grupa="Kopie",
        )
    )
    baza.zapisz_automat(
        Automat(
            id="pulsator:p1",
            maszyna="laptop",
            zrodlo="pulsator",
            nazwa="Poczta",
            polecenie="claude -p",
            harmonogram_slowami="co 15 min",
            grupa="Poczta",
            skill="inbox",
        )
    )
    baza.zapisz_automat(
        Automat(
            id="cron:ukryty",
            maszyna="laptop",
            zrodlo="cron",
            nazwa="Ukryty",
            polecenie="/bin/true",
            schowany=True,
        )
    )
    baza.dodaj_przebieg(
        Przebieg(
            automat_id="cron:kopia",
            start=TERAZ - timedelta(minutes=30),
            koniec=TERAZ - timedelta(minutes=29),
            wynik="udany",
            kod=0,
            czas_s=60.0,
        )
    )
    baza.zapisz_terminy("cron:kopia", [TERAZ + timedelta(hours=2)], TERAZ)


def _podepnij_cli(
    monkeypatch: pytest.MonkeyPatch,
    baza: Baza,
    polecenia: UdawanePolecenia | None = None,
    sterowniki: dict[str, Sterownik] | None = None,
) -> UdawanePolecenia:
    system = polecenia or UdawanePolecenia()
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "zegar_systemu", lambda: StalyZegar(TERAZ))
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: system)
    if sterowniki is not None:
        monkeypatch.setattr(cli, "sterowniki_systemu", lambda *_a, **_k: sterowniki)
    return system


def test_S1_S17_stan_json_rowny_api_stan_bez_hasla_i_zapisow(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S1, S17: wydruk `pulsator stan --json` równy GET /api/stan, bez hasła i bez zapisu."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "brak-hasla"))
    _przygotuj_baze(baza)
    system = _podepnij_cli(monkeypatch, baza)

    klient = zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))
    )
    dane_http = klient.get("/api/stan").json()

    assert cli.main(["stan", "--json"]) == 0
    dane_cli = json.loads(capsys.readouterr().out)

    assert dane_cli["wersja"]["start_panelu"] is None
    assert dane_http["wersja"]["start_panelu"] == TERAZ.isoformat()
    # CLI dokłada kondycję zbieracza (Pulsator-46); pyta o nią systemd, niczego nie zapisuje.
    assert dane_cli.pop("zbieracz")["ostatni_obieg"] is None
    assert dane_cli == {**dane_http, "wersja": {**dane_http["wersja"], "start_panelu": None}}
    odczyty = {"is-active", "journalctl", "print"}
    assert all(odczyty & set(w) for w in system.wywolania)


def test_S7_automat_json_rowny_api_automat(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    """S7: wydruk `pulsator automat <id> --json` równy GET /api/automat/{id}."""
    _przygotuj_baze(baza)
    _podepnij_cli(monkeypatch, baza)

    klient = zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))
    )
    dane_http = klient.get("/api/automat/cron:kopia").json()

    assert cli.main(["automat", "cron:kopia", "--json"]) == 0
    dane_cli = json.loads(capsys.readouterr().out)
    assert dane_cli == dane_http


def test_automat_json_nieznany_daje_blad_json_i_kod_1(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    _podepnij_cli(monkeypatch, baza)
    assert cli.main(["automat", "brak", "--json"]) == 1
    wynik = json.loads(capsys.readouterr().out)
    assert wynik == {"blad": napisy()["automat_nieznany"]}


def test_version_json_zwraca_numer_commit_date(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as wyjscie:
        cli.main(["--version", "--json"])
    assert wyjscie.value.code == 0
    dane = json.loads(capsys.readouterr().out)
    assert dane == {
        "numer": TESTOWA_WERSJA.numer,
        "commit": TESTOWA_WERSJA.commit,
        "data": TESTOWA_WERSJA.data,
    }


def test_S11_S12_S23_akcja_schowaj_odkryj_grupa_jak_w_panelu(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    """S11, S12, S23: akcje schowaj, odkryj i grupa z CLI zmieniają bazę tak samo jak panel."""
    _przygotuj_baze(baza)
    _podepnij_cli(monkeypatch, baza)

    assert cli.main(["akcja", "cron:kopia", "schowaj"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "cron:kopia", "schowany": True}
    assert baza.automat("cron:kopia").schowany is True  # type: ignore[union-attr]

    assert cli.main(["akcja", "cron:kopia", "odkryj"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "cron:kopia", "schowany": False}
    assert baza.automat("cron:kopia").schowany is False  # type: ignore[union-attr]

    assert cli.main(["akcja", "cron:kopia", "grupa", "--grupa", "Backup"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "cron:kopia", "grupa": "Backup"}
    zmieniony = baza.automat("cron:kopia")
    assert zmieniony is not None and zmieniony.grupa == "Backup" and zmieniony.grupa_uzytkownika

    assert cli.main(["akcja", "cron:kopia", "grupa"]) == 1
    assert json.loads(capsys.readouterr().out) == {"blad": napisy()["pusta_nazwa_grupy"]}


def test_S30_S31_akcja_sterowania_zmienia_to_samo_co_panel(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    """S30, S31: uruchom, wstrzymaj, wznów i usuń z CLI działają tak samo jak w panelu."""
    _przygotuj_baze(baza)
    harmonogram = UdawanyHarmonogram()
    sterowniki: dict[str, Sterownik] = {"pulsator": SterownikPulsatora(harmonogram)}
    _podepnij_cli(monkeypatch, baza, sterowniki=sterowniki)

    assert cli.main(["akcja", "pulsator:p1", "uruchom"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "pulsator:p1", "uruchomiony": True}

    assert cli.main(["akcja", "pulsator:p1", "usun"]) == 1
    assert json.loads(capsys.readouterr().out) == {"blad": napisy()["usun_najpierw_wstrzymaj"]}

    assert cli.main(["akcja", "pulsator:p1", "wstrzymaj"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "pulsator:p1", "wstrzymany": True}
    assert baza.automat("pulsator:p1").wstrzymany is True  # type: ignore[union-attr]

    assert cli.main(["akcja", "pulsator:p1", "wznow"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "pulsator:p1", "wstrzymany": False}
    assert baza.automat("pulsator:p1").wstrzymany is False  # type: ignore[union-attr]

    assert cli.main(["akcja", "pulsator:p1", "wstrzymaj"]) == 0
    capsys.readouterr()
    assert cli.main(["akcja", "pulsator:p1", "usun"]) == 0
    assert json.loads(capsys.readouterr().out) == {"id": "pulsator:p1", "usuniety": True}
    assert baza.automat("pulsator:p1") is None
    assert harmonogram.wywolania == [
        ("uruchom_teraz", "pulsator:p1"),
        ("wstrzymaj", "pulsator:p1"),
        ("wznow", "pulsator:p1"),
        ("wstrzymaj", "pulsator:p1"),
        ("usun", "pulsator:p1"),
    ]


def test_S16_akcja_sledz_i_wylacz_sledzenie_przez_cli(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    """S16: `pulsator akcja <id> sledz` i `wylacz-sledzenie` przepinają i cofają wpis crona."""
    wiersz = "0 3 * * * /usr/local/bin/kopia.sh # Kopia\n"
    from pulsator.zrodla.cron import rozbierz_wiersz_crona

    rozbity = rozbierz_wiersz_crona(wiersz.strip())
    assert rozbity is not None
    baza.zapisz_automat(
        Automat(
            id=rozbity.id,
            maszyna="laptop",
            zrodlo="cron",
            nazwa="Kopia",
            polecenie=rozbity.polecenie,
        )
    )
    crontab = [wiersz]

    class UdawanyCrontab(UdawanePolecenia):
        def uruchom(
            self,
            polecenie: list[str],
            kodowanie: str | None = None,
            limit_s: float | None = None,
            wejscie: str | None = None,
        ) -> WynikPolecenia:
            self.wywolania.append(list(polecenie))
            if polecenie == ["crontab", "-l"]:
                return WynikPolecenia(0, crontab[0], "")
            if polecenie == ["crontab", "-"]:
                crontab[0] = wejscie or ""
                return WynikPolecenia(0, "", "")
            return WynikPolecenia(127, "", "nieznane")

    _podepnij_cli(monkeypatch, baza, polecenia=UdawanyCrontab())
    monkeypatch.setattr(cli, "sciezka_pulsatora", lambda: "/opt/bin/pulsator")

    assert cli.main(["akcja", rozbity.id, "sledz"]) == 0
    odp_wlacz = json.loads(capsys.readouterr().out)
    assert odp_wlacz["id"] == rozbity.id and odp_wlacz["sledzony"] is True
    assert f"/opt/bin/pulsator uruchom {rozbity.id}" in crontab[0]
    assert baza.automat(rozbity.id).sledzony is True  # type: ignore[union-attr]

    assert cli.main(["akcja", rozbity.id, "wylacz-sledzenie"]) == 0
    odp_wylacz = json.loads(capsys.readouterr().out)
    assert odp_wylacz["id"] == rozbity.id and odp_wylacz["sledzony"] is False
    assert crontab[0] == wiersz
    assert baza.automat(rozbity.id).sledzony is False  # type: ignore[union-attr]


def test_akcja_nieznana_i_nieznany_automat_daja_json_z_pl_json(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    _podepnij_cli(monkeypatch, baza)
    assert cli.main(["akcja", "brak", "schowaj"]) == 1
    assert json.loads(capsys.readouterr().out) == {"blad": napisy()["nie_znaleziono_automatu"]}

    assert cli.main(["akcja", "brak", "nieistniejaca"]) == 1
    assert json.loads(capsys.readouterr().out) == {"blad": napisy()["nieznana_akcja"]}


def test_akcja_blad_sledzenia_i_stronicowanie_automatu(
    monkeypatch: pytest.MonkeyPatch, baza: Baza, capsys: pytest.CaptureFixture[str]
) -> None:
    _przygotuj_baze(baza)
    _podepnij_cli(monkeypatch, baza)

    assert cli.main(["akcja", "pulsator:p1", "sledz"]) == 1
    assert json.loads(capsys.readouterr().out) == {"blad": napisy()["sledz_tylko_cron"]}

    klient = zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))
    )
    assert cli.main(["automat", "cron:kopia", "--limit", "1", "--pomin", "0", "--json"]) == 0
    assert (
        json.loads(capsys.readouterr().out)
        == klient.get("/api/automat/cron:kopia?limit=1&pomin=0").json()
    )
