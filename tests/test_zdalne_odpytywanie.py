"""Testy równoległego odpytywania zdalnych komputerów przez SSH i zapisu migawek (S1, S17)."""

import asyncio
import json
import stat
import time
from collections.abc import Coroutine
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zdalne.komputery import znajdz_komputer
from pulsator.zdalne.odpytywacz import (
    LIMIT_ODCZYTU_S,
    ODSTEP_ZDALNYCH_S,
    obieg_zdalnych,
)
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ
from tests.udawany_ssh import UdawanySsh


def uruchom_async[T](korutyna: Coroutine[Any, Any, T]) -> T:
    """Uruchamia korutynę w osobnym wątku (Playwright trzyma pętlę asyncio w głównym)."""
    with ThreadPoolExecutor(max_workers=1) as pula:
        return pula.submit(asyncio.run, korutyna).result()


def _wstaw_komputer(
    baza: Baza,
    nazwa: str,
    adres_ssh: str,
    *,
    system: str = "",
    wersja: str | None = None,
    commit: str | None = None,
    dodany: str | None = None,
) -> None:
    with baza.polaczenie:
        baza.polaczenie.execute(
            'INSERT INTO komputer (nazwa, adres_ssh, system, wersja, "commit", dodany)'
            " VALUES (?, ?, ?, ?, ?, ?)",
            (nazwa, adres_ssh, system, wersja, commit, dodany or TERAZ.isoformat()),
        )


def _zapisz_zdalny_automat(sciezka_bazy: Path, automat: Automat) -> None:
    zdalna = Baza(sciezka_bazy)
    try:
        zdalna.zapisz_automat(automat)
    finally:
        zdalna.zamknij()


def _skrypt_pulsatora(home: Path, tresc: str) -> Path:
    plik = home / ".local" / "bin" / "pulsator"
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_text(tresc, encoding="utf-8")
    plik.chmod(plik.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return plik


def test_stale_odstepu_i_limitu_odczytu() -> None:
    assert ODSTEP_ZDALNYCH_S == 60.0
    assert LIMIT_ODCZYTU_S == 20.0


def test_S1_S17_obieg_zapisuje_migawke_i_metadane_bez_zapisow_na_zdalnym(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S1, S17: obieg woła tylko `pulsator stan --json` i zapisuje migawkę z chwilą odczytu."""
    _, dane_vps = udawany_ssh.dodaj_host("root@vps")
    _zapisz_zdalny_automat(
        dane_vps / "pulsator" / "pulsator.sqlite",
        Automat(
            id="cron:kopia",
            maszyna="vps",
            zrodlo="cron",
            nazwa="Kopia na VPS",
            polecenie="/usr/local/bin/kopia.sh",
            grupa="Kopie",
        ),
    )
    _wstaw_komputer(baza, "vps", "root@vps")

    wyniki = uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(TERAZ)))

    assert wyniki == {"vps": True}
    komp = znajdz_komputer(baza, "vps")
    assert komp is not None
    assert komp.ostatni_odczyt == TERAZ.isoformat()
    assert komp.ostatni_blad is None
    assert komp.system != ""
    assert komp.wersja is not None
    assert komp.migawka_stanu is not None
    migawka = json.loads(komp.migawka_stanu)
    assert [a["id"] for a in migawka["automaty"]] == ["cron:kopia"]

    wywolania = udawany_ssh.wywolania()
    assert len(wywolania) == 1
    assert "stan --json" in wywolania[0]["polecenie"]
    assert "akcja" not in wywolania[0]["polecenie"]


def test_blad_polaczenia_zapisuje_ostatni_blad_i_zostawia_stara_migawke(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """Gdy połączenie padnie, ostatni_blad ma przyczynę, a stara migawka i chwila zostają."""
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    _zapisz_zdalny_automat(
        dane_vps / "pulsator" / "pulsator.sqlite",
        Automat(id="cron:a1", maszyna="vps", zrodlo="cron", nazwa="Zadanie", polecenie="echo ok"),
    )
    _wstaw_komputer(baza, "vps", "vps")

    # Pierwszy obieg udany
    assert uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(TERAZ))) == {
        "vps": True
    }
    po_pierwszym = znajdz_komputer(baza, "vps")
    assert po_pierwszym is not None and po_pierwszym.migawka_stanu is not None
    stara_migawka = po_pierwszym.migawka_stanu

    # Drugi obieg: brak połączenia (błąd SSH na stderr, kod 255)
    skrypt = _skrypt_pulsatora(
        home_vps,
        "#!/bin/sh\necho 'ssh: connect to host vps: Connection refused' >&2\nexit 255\n",
    )
    pozniej = TERAZ + timedelta(minutes=1)
    assert uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(pozniej))) == {
        "vps": False
    }
    po_bledzie = znajdz_komputer(baza, "vps")
    assert po_bledzie is not None
    assert po_bledzie.migawka_stanu == stara_migawka
    assert po_bledzie.ostatni_odczyt == TERAZ.isoformat()
    assert po_bledzie.ostatni_blad is not None
    assert "Connection refused" in po_bledzie.ostatni_blad

    # Trzeci obieg: połączenie wraca -> błąd znika, odczyt zaktualizowany
    skrypt.unlink()
    jeszcze_pozniej = TERAZ + timedelta(minutes=2)
    assert uruchom_async(
        obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(jeszcze_pozniej))
    ) == {"vps": True}
    po_powrocie = znajdz_komputer(baza, "vps")
    assert po_powrocie is not None
    assert po_powrocie.ostatni_blad is None
    assert po_powrocie.ostatni_odczyt == jeszcze_pozniej.isoformat()


def test_komputery_odpytywane_rownolegle_wolny_nie_blokuje_szybkiego(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """Wolny komputer przekraczający limit nie blokuje zapisu migawki szybkiego komputera."""
    home_wolny, _ = udawany_ssh.dodaj_host("wolny")
    _, dane_szybki = udawany_ssh.dodaj_host("szybki")
    _skrypt_pulsatora(home_wolny, "#!/bin/sh\nsleep 10\n")
    _zapisz_zdalny_automat(
        dane_szybki / "pulsator" / "pulsator.sqlite",
        Automat(id="cron:s1", maszyna="szybki", zrodlo="cron", nazwa="Szybki", polecenie="true"),
    )
    _wstaw_komputer(baza, "wolny", "wolny")
    _wstaw_komputer(baza, "szybki", "szybki")

    szybki_zapisany_przed_koncem = False

    async def uruchom_i_sprawdz() -> dict[str, bool]:
        nonlocal szybki_zapisany_przed_koncem
        zadanie = asyncio.create_task(
            obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(TERAZ), limit_s=1.2)
        )
        # Czekaj krótko: szybki powinien zapisać migawkę, zanim wolny dobije do limit_s=1.2s
        for _ in range(30):
            await asyncio.sleep(0.03)
            k = znajdz_komputer(baza, "szybki")
            if k is not None and k.migawka_stanu is not None and not zadanie.done():
                szybki_zapisany_przed_koncem = True
                break
        return await zadanie

    start = time.monotonic()
    wyniki = uruchom_async(uruchom_i_sprawdz())
    czas_s = time.monotonic() - start

    assert wyniki == {"wolny": False, "szybki": True}
    assert szybki_zapisany_przed_koncem, "szybki komputer czekał na wolnego"
    assert czas_s < 4.0, f"limit nie zatrzymał wolnego komputera ({czas_s:.2f} s)"

    wolny = znajdz_komputer(baza, "wolny")
    assert wolny is not None
    assert wolny.ostatni_blad == napisy()["zdalny_przekroczony_czas"]
    assert wolny.migawka_stanu is None


def test_obieg_uzywa_limitu_20s_i_obsluguje_zly_json_oraz_zly_adres(baza: Baza) -> None:
    """Domyślny limit to 20 s; nieprawidłowy JSON i zły adres SSH zapisują czytelny błąd."""
    _wstaw_komputer(baza, "zly-json", "vps")
    _wstaw_komputer(baza, "zly-adres", "vps; rm -rf /")

    class ZlyJsonPolecenia(UdawanePolecenia):
        def uruchom(
            self,
            polecenie: list[str],
            kodowanie: str | None = None,
            limit_s: float | None = None,
            wejscie: str | None = None,
        ) -> WynikPolecenia:
            super().uruchom(polecenie, kodowanie, limit_s, wejscie)
            return WynikPolecenia(0, "to nie jest json", "")

    polecenia = ZlyJsonPolecenia()
    wyniki = uruchom_async(obieg_zdalnych(baza, polecenia, StalyZegar(TERAZ)))

    assert wyniki == {"zly-json": False, "zly-adres": False}
    assert polecenia.limity == [20.0]

    k_json = znajdz_komputer(baza, "zly-json")
    assert k_json is not None
    assert k_json.ostatni_blad == napisy()["zdalny_zly_json"]

    k_adres = znajdz_komputer(baza, "zly-adres")
    assert k_adres is not None
    assert k_adres.ostatni_blad == napisy()["ssh_zly_adres"]
