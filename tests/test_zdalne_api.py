"""Testy API odczytu wielu komputerów: /api/komputery, /api/stan, /api/automat i pętla panelu."""

import platform
import stat
import time
from datetime import timedelta
from pathlib import Path

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.system import WynikPolecenia
from pulsator.zdalne.odpytywacz import obieg_zdalnych
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import rozbierz_wiersz_crona
from tests.conftest import TERAZ, TESTOWA_WERSJA, nowy_dostep, zaloguj
from tests.test_zdalne_odpytywanie import uruchom_async
from tests.udawany_ssh import UdawanySsh

WIERSZ_CRONA = "0 3 * * * /usr/local/bin/kopia.sh # Kopia na VPS\n"


def wstaw_komputer(
    baza: Baza,
    nazwa: str,
    adres_ssh: str,
    *,
    system: str = "Linux",
    wersja: str | None = "0.1.0",
    commit: str | None = None,
    ostatni_odczyt: str | None = None,
    ostatni_blad: str | None = None,
    migawka_stanu: str | None = None,
    dodany: str | None = None,
) -> None:
    with baza.polaczenie:
        baza.polaczenie.execute(
            'INSERT INTO komputer (nazwa, adres_ssh, system, wersja, "commit",'
            " ostatni_odczyt, ostatni_blad, migawka_stanu, dodany)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                nazwa,
                adres_ssh,
                system,
                wersja,
                commit,
                ostatni_odczyt,
                ostatni_blad,
                migawka_stanu,
                dodany or TERAZ.isoformat(),
            ),
        )


def przygotuj_zdalnego_crona(home: Path, dane: Path) -> tuple[str, Path, Path]:
    rozbity = rozbierz_wiersz_crona(WIERSZ_CRONA.strip())
    assert rozbity is not None
    sciezka_bazy = dane / "pulsator" / "pulsator.sqlite"
    zdalna = Baza(sciezka_bazy)
    try:
        zdalna.zapisz_automat(
            Automat(
                id=rozbity.id,
                maszyna="vps",
                zrodlo="cron",
                nazwa="Kopia na VPS",
                polecenie=rozbity.polecenie,
                harmonogram_slowami="codziennie 03:00",
                grupa="Kopie",
            )
        )
    finally:
        zdalna.zamknij()
    plik_danych = home / "crontab.txt"
    plik_danych.write_text(WIERSZ_CRONA, encoding="utf-8")
    skrypt = home / ".local" / "bin" / "crontab"
    skrypt.parent.mkdir(parents=True, exist_ok=True)
    skrypt.write_text(
        "#!/bin/sh\n"
        f'PLIK="{plik_danych}"\n'
        'if [ "$1" = "-l" ]; then\n'
        '    [ -f "$PLIK" ] && cat "$PLIK" && exit 0\n'
        '    echo "no crontab for user" >&2; exit 1\n'
        'elif [ "$1" = "-" ]; then\n'
        '    cat > "$PLIK"\n'
        "else\n"
        '    cp "$1" "$PLIK"\n'
        "fi\n",
        encoding="utf-8",
    )
    skrypt.chmod(skrypt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return rozbity.id, sciezka_bazy, plik_danych


def klient_panelu(baza: Baza, udawany_ssh: UdawanySsh) -> TestClient:
    return zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                polecenia=udawany_ssh.polecenia,
                dostep=nowy_dostep(),
            )
        )
    )


def test_S33_api_komputery_wymaga_logowania_i_daje_glowny_pierwszy(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S33: /api/komputery za logowaniem; główny z platform.node() pierwszy, porównanie commita."""
    bez_sesji = TestClient(
        utworz_aplikacje(
            baza=baza,
            zegar=StalyZegar(TERAZ),
            polecenia=udawany_ssh.polecenia,
            dostep=nowy_dostep(),
        )
    )
    assert bez_sesji.get("/api/komputery").status_code == 401

    wstaw_komputer(
        baza,
        "vps",
        "root@vps",
        system="Linux",
        wersja="0.1.0",
        commit=TESTOWA_WERSJA.commit,
        ostatni_odczyt=TERAZ.isoformat(),
        dodany="2026-12-06T09:00:00+00:00",
    )
    wstaw_komputer(
        baza,
        "mac",
        "jan@192.0.2.10",
        system="Darwin",
        wersja="0.1.0",
        commit="1111111",
        ostatni_odczyt="2026-12-06T10:00:00+00:00",
        ostatni_blad="Connection timed out",
        dodany="2026-12-06T10:00:00+00:00",
    )

    klient = klient_panelu(baza, udawany_ssh)
    odp = klient.get("/api/komputery")
    assert odp.status_code == 200
    lista = odp.json()["komputery"]

    assert [k["nazwa"] for k in lista] == [platform.node(), "vps", "mac"]
    glowny, vps, mac = lista
    assert glowny["glowny"] is True and glowny["aktualny"] is True
    assert glowny["system"] == platform.system()
    assert glowny["wersja"] == TESTOWA_WERSJA.numer
    assert glowny["commit"] == TESTOWA_WERSJA.commit
    assert glowny["ostatni_odczyt"] == TERAZ.isoformat()
    assert glowny["blad"] is None

    assert vps["glowny"] is False and vps["aktualny"] is True and vps["blad"] is None
    assert mac["glowny"] is False and mac["system"] == "Darwin" and mac["aktualny"] is False
    assert mac["blad"] == "Connection timed out"
    assert udawany_ssh.wywolania() == []


def test_S1_api_stan_z_migawki_ponizej_50ms_bez_ssh_i_z_bledem(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S1: GET /api/stan?komputer=X zwraca migawkę z odczyt i blad w < 50 ms bez SSH."""
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    automat_id, _, _ = przygotuj_zdalnego_crona(home_vps, dane_vps)
    wstaw_komputer(baza, "vps", "vps")

    # Przed pierwszym odczytem zwraca pusty stan z odczyt=None bez SSH
    klient = klient_panelu(baza, udawany_ssh)
    pusty = klient.get("/api/stan?komputer=vps")
    assert pusty.status_code == 200
    assert pusty.json()["odczyt"] is None
    assert pusty.json()["automaty"] == []
    assert udawany_ssh.wywolania() == []

    # Po obiegu zwraca migawkę w < 50 ms bez SSH
    assert uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(TERAZ))) == {
        "vps": True
    }
    ile_przed = len(udawany_ssh.wywolania())

    start = time.perf_counter()
    odp = klient.get("/api/stan?komputer=vps")
    czas_ms = (time.perf_counter() - start) * 1000.0

    assert odp.status_code == 200
    assert czas_ms < 50.0, f"GET /api/stan?komputer=vps trwało {czas_ms:.1f} ms (limit 50 ms)"
    assert len(udawany_ssh.wywolania()) == ile_przed
    dane = odp.json()
    assert dane["odczyt"] == TERAZ.isoformat()
    assert dane["blad"] is None
    assert [a["id"] for a in dane["automaty"]] == [automat_id]

    # Po awarii połączenia stara migawka zostaje, a pole blad ma komunikat
    skrypt = home_vps / ".local" / "bin" / "pulsator"
    skrypt.write_text("#!/bin/sh\necho 'No route to host' >&2\nexit 255\n", encoding="utf-8")
    skrypt.chmod(skrypt.stat().st_mode | stat.S_IXUSR)
    uruchom_async(
        obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(TERAZ + timedelta(minutes=1)))
    )

    odp_blad = klient.get("/api/stan?komputer=vps")
    assert odp_blad.status_code == 200
    dane_blad = odp_blad.json()
    assert [a["id"] for a in dane_blad["automaty"]] == [automat_id]
    assert dane_blad["odczyt"] == TERAZ.isoformat()
    assert "No route to host" in dane_blad["blad"]


def test_S7_api_automat_zdalny_wola_pulsator_automat_przez_ssh(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S7: GET /api/automat/{id}?komputer=X woła `pulsator automat` przez SSH."""
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    automat_id, _, _ = przygotuj_zdalnego_crona(home_vps, dane_vps)
    wstaw_komputer(baza, "vps", "vps")

    klient = klient_panelu(baza, udawany_ssh)
    odp = klient.get(f"/api/automat/{automat_id}?komputer=vps&limit=5&pomin=0")
    assert odp.status_code == 200
    dane = odp.json()
    assert dane["id"] == automat_id
    assert dane["nazwa"] == "Kopia na VPS"

    wywolania = udawany_ssh.wywolania()
    assert len(wywolania) == 1
    assert "automat" in wywolania[0]["polecenie"]
    assert "--limit 5" in wywolania[0]["polecenie"]

    brak = klient.get("/api/automat/nie-ma?komputer=vps")
    assert brak.status_code == 404
    assert brak.json() == {"blad": napisy()["automat_nieznany"]}


def test_cykl_zycia_panelu_uruchamia_petle_zdalnych(baza: Baza, udawany_ssh: UdawanySsh) -> None:
    """Pętla odpytywania rusza w cyklu życia panelu obok zbieracza i zapisuje migawkę."""
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    automat_id, _, _ = przygotuj_zdalnego_crona(home_vps, dane_vps)
    wstaw_komputer(baza, "vps", "vps")

    class SshBezCrontaba:
        def uruchom(
            self,
            polecenie: list[str],
            kodowanie: str | None = None,
            limit_s: float | None = None,
            wejscie: str | None = None,
        ) -> WynikPolecenia:
            if polecenie == ["crontab", "-l"]:
                return WynikPolecenia(1, "", "no crontab for user")
            return udawany_ssh.polecenia.uruchom(polecenie, kodowanie, limit_s, wejscie)

    app = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        zrodla=lambda: {},
        polecenia=SshBezCrontaba(),
        dostep=nowy_dostep(),
    )
    with TestClient(app) as klient:
        zaloguj(klient)
        dane: dict[str, object] = {}
        for _ in range(60):
            dane = klient.get("/api/stan?komputer=vps").json()
            if dane.get("odczyt") is not None:
                break
            time.sleep(0.05)
        assert dane.get("odczyt") == TERAZ.isoformat()
        automaty = dane.get("automaty")
        assert isinstance(automaty, list) and [a["id"] for a in automaty] == [automat_id]
