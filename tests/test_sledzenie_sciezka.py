"""Testy pełnej ścieżki `pulsator` w wierszach crona z nakładką i naprawy starych wierszy (S16)."""

import asyncio
import shutil
import subprocess
import threading
from functools import partial
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.panel import utworz_aplikacje
from pulsator.sledzenie import napraw_sciezki_w_crontabie
from pulsator.sterowanie.cron import DOPISEK, SterownikCron
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zbieracz import petla_zbieracza, zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron, rozbierz_wiersz_crona
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.test_sledzenie import CRONTAB, UdawanyCrontab

PROGRAM = "/home/u/.local/share/uv/tools/pulsator/bin/pulsator"
GOLY = "*/30 * * * * pulsator uruchom cron:b496abc201ed"
NAPRAWIONY = f"*/30 * * * * {PROGRAM} uruchom cron:b496abc201ed"
PATH_CRONA = "/usr/bin:/bin"


def _zrodlo(polecenia: UdawanePolecenia) -> ZrodloCron:
    return ZrodloCron(polecenia, StalyZegar(TERAZ), maszyna="m", uzytkownik="u")


def _aplikacja(baza: Baza, polecenia: UdawanyCrontab, program: str = PROGRAM) -> TestClient:
    return TestClient(
        utworz_aplikacje(
            baza=baza,
            zegar=StalyZegar(TERAZ),
            zrodla=lambda: {"cron": _zrodlo(polecenia)},
            polecenia=polecenia,
            dostep=nowy_dostep(),
            program=program,
        )
    )


def _udawany_program(katalog: Path) -> Path:
    """Program `pulsator`, który zapisuje swoje argumenty obok siebie."""
    katalog.mkdir(parents=True)
    program = katalog / "pulsator"
    program.write_text('#!/bin/sh\necho "$@" > "$(dirname "$0")/wywolanie.txt"\n')
    program.chmod(0o755)
    return program


def _jak_cron(polecenie: str) -> subprocess.CompletedProcess[str]:
    """Uruchamia polecenie wiersza tak jak cron: puste środowisko, PATH tylko /usr/bin:/bin."""
    return subprocess.run(
        ["env", "-i", f"PATH={PATH_CRONA}", "sh", "-c", polecenie],
        capture_output=True,
        text=True,
        check=False,
    )


def test_S16_sledz_wpisuje_pelna_sciezke_ktora_cron_znajduje(baza: Baza, tmp_path: Path) -> None:
    """S16: po »Śledź wynik« wiersz zaczyna się pełną ścieżką i cron uruchamia nakładkę."""
    program = _udawany_program(tmp_path / "uv" / "bin")
    polecenia = UdawanyCrontab(CRONTAB, baza.sciezka.parent / "kopie-crontaba")
    zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ)
    cel = next(a for a in baza.automaty() if a.nazwa == "pobierz")
    klient = zaloguj(_aplikacja(baza, polecenia, str(program)))

    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200

    wiersz = next(w for w in polecenia.crontab.splitlines() if cel.id in w)
    rozbity = rozbierz_wiersz_crona(wiersz)
    assert rozbity is not None and rozbity.nakladka and rozbity.id == cel.id
    assert rozbity.polecenie.startswith(f"{program} uruchom ")
    wynik = _jak_cron(rozbity.polecenie)
    assert wynik.returncode == 0, wynik.stderr
    assert (program.parent / "wywolanie.txt").read_text().split() == ["uruchom", cel.id]


@pytest.mark.skipif(
    shutil.which("pulsator", path=PATH_CRONA) is not None, reason="pulsator w /usr/bin"
)
def test_goly_wiersz_nie_dziala_w_srodowisku_crona() -> None:
    """Przyczyna błędu: sama nazwa `pulsator` nie jest w PATH crona."""
    assert _jak_cron("pulsator uruchom cron:b496abc201ed").returncode == 127


def test_naprawa_starego_wiersza_zmienia_tylko_ten_wiersz(tmp_path: Path) -> None:
    """Wiersz z samym `pulsator uruchom` dostaje pełną ścieżkę; kopia powstaje przed zapisem."""
    stary = CRONTAB + GOLY + "  # indeks_notatek\n"
    polecenia = UdawanyCrontab(stary, tmp_path / "kopie-crontaba")

    kopia = napraw_sciezki_w_crontabie(polecenia, StalyZegar(TERAZ), tmp_path, PROGRAM)

    assert polecenia.crontab == CRONTAB + NAPRAWIONY + "  # indeks_notatek\n"
    assert kopia is not None and kopia.read_text(encoding="utf-8") == stary
    assert polecenia.kopie_przed_zapisem == [[kopia]]
    assert [a.id for a in _zrodlo(polecenia).automaty()][-1] == "cron:b496abc201ed"
    assert napraw_sciezki_w_crontabie(polecenia, StalyZegar(TERAZ), tmp_path, PROGRAM) is None
    assert sum(w == ["crontab", "-"] for w in polecenia.wywolania) == 1


def test_naprawa_obejmuje_wstrzymane_wiersze_i_omija_inne(tmp_path: Path) -> None:
    """Wstrzymane wiersze z nakładką też dostają ścieżkę; zwykłe komentarze i wpisy zostają."""
    harmonogram = "0 9 * * * pulsator uruchom pulsator:raport # pulsator:raport"
    stary = (
        f"#{GOLY}{DOPISEK}\n"
        f"# pulsator-wstrzymany: {harmonogram}\n"
        "# 0 4 * * * pulsator uruchom cron:stary\n"
        "0 1 * * * ~/bin/pulsator-kopia.sh\n"
        f"5 * * * * {PROGRAM} uruchom cron:juz\n"
    )
    polecenia = UdawanyCrontab(stary, tmp_path / "kopie-crontaba")
    napraw_sciezki_w_crontabie(polecenia, StalyZegar(TERAZ), tmp_path, PROGRAM)
    assert polecenia.crontab == stary.replace(f"#{GOLY}", f"#{NAPRAWIONY}").replace(
        harmonogram, harmonogram.replace("pulsator uruchom", f"{PROGRAM} uruchom")
    )


def test_naprawa_bez_pelnej_sciezki_programu_nic_nie_zapisuje(tmp_path: Path) -> None:
    """Gdy nie wiadomo, gdzie leży program, wiersz zostaje i crontab nie jest zapisywany."""
    polecenia = UdawanyCrontab(GOLY + "\n", tmp_path / "kopie-crontaba")
    assert napraw_sciezki_w_crontabie(polecenia, StalyZegar(TERAZ), tmp_path, "pulsator") is None
    assert polecenia.crontab == GOLY + "\n"
    assert ["crontab", "-"] not in polecenia.wywolania


def test_sciezka_ze_spacja_zostaje_rozpoznana_jako_nakladka(tmp_path: Path) -> None:
    """Ścieżka w cudzysłowie nadal daje ten sam automat z nakładką."""
    polecenia = UdawanyCrontab(GOLY + "\n", tmp_path / "kopie-crontaba")
    napraw_sciezki_w_crontabie(polecenia, StalyZegar(TERAZ), tmp_path, "/home/u/a b/pulsator")
    assert polecenia.crontab == "*/30 * * * * '/home/u/a b/pulsator' uruchom cron:b496abc201ed\n"
    (automat,) = _zrodlo(polecenia).automaty()
    assert automat.id == "cron:b496abc201ed" and automat.sledzony


def test_S16_start_panelu_naprawia_stary_wiersz(baza: Baza) -> None:
    """S16: przy starcie panelu wiersz z samym `pulsator uruchom` dostaje pełną ścieżkę."""
    polecenia = UdawanyCrontab(CRONTAB + GOLY + "\n", baza.sciezka.parent / "kopie-crontaba")
    with _aplikacja(baza, polecenia):
        assert polecenia.crontab == CRONTAB + NAPRAWIONY + "\n"
    assert len(list((baza.sciezka.parent / "kopie-crontaba").glob("crontab-*.txt"))) == 1


def test_S17_start_panelu_bez_starych_wierszy_nie_zapisuje(baza: Baza) -> None:
    """S17: crontab bez wierszy do naprawy zostaje nietknięty przy starcie panelu."""
    polecenia = UdawanyCrontab(CRONTAB, baza.sciezka.parent / "kopie-crontaba")
    with _aplikacja(baza, polecenia):
        pass
    assert polecenia.crontab == CRONTAB
    assert ["crontab", "-"] not in polecenia.wywolania


def test_S16_kazdy_obieg_zbieracza_naprawia_stary_wiersz(baza: Baza, tmp_path: Path) -> None:
    """S16: obieg zbieracza naprawia wiersz, który pojawił się po starcie panelu."""
    polecenia = UdawanyCrontab(GOLY + "\n", tmp_path / "kopie-crontaba")
    naprawa = partial(napraw_sciezki_w_crontabie, polecenia, StalyZegar(TERAZ), tmp_path, PROGRAM)
    obiegi: list[str] = []

    def przed_obiegiem() -> None:
        naprawa()
        obiegi.append(polecenia.crontab)
        if len(obiegi) == 1:
            polecenia.crontab = GOLY + "\n"  # ktoś znów wpisał stary wiersz

    async def przebieg() -> None:
        zadanie = asyncio.create_task(
            petla_zbieracza(
                baza, lambda: {}, StalyZegar(TERAZ), odstep_s=0.01, przed_obiegiem=przed_obiegiem
            )
        )
        while len(obiegi) < 2:
            await asyncio.sleep(0.01)
        zadanie.cancel()

    # osobny wątek: inne testy (Playwright) zostawiają w głównym wątku działającą pętlę asyncio
    watek = threading.Thread(target=lambda: asyncio.run(asyncio.wait_for(przebieg(), timeout=5)))
    watek.start()
    watek.join(timeout=10)
    assert obiegi[:2] == [NAPRAWIONY + "\n", NAPRAWIONY + "\n"]


def _sterownik(tmp_path: Path, crontab: str) -> tuple[SterownikCron, UdawanyCrontab]:
    polecenia = UdawanyCrontab(crontab, tmp_path)
    plik = tmp_path / "crontab-nowy.txt"
    polecenia.wyniki[("crontab", str(plik))] = WynikPolecenia(0, "", "")
    sterownik = SterownikCron(
        polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path, uzytkownik="u", program=PROGRAM
    )
    return sterownik, polecenia


def _sledzony() -> Automat:
    (automat,) = _zrodlo(UdawanyCrontab(GOLY + "\n", Path("/nie-ma"))).automaty()
    return automat


def test_S16_wstrzymanie_i_wznowienie_wpisuja_pelna_sciezke(tmp_path: Path) -> None:
    """S16: »Wstrzymaj« i »Wznów« śledzonego wpisu zostawiają w nim pełną ścieżkę programu."""
    sterownik, _ = _sterownik(tmp_path, GOLY + "\n")
    sterownik.wstrzymaj(_sledzony())
    plik = tmp_path / "crontab-nowy.txt"
    assert plik.read_text(encoding="utf-8") == f"#{NAPRAWIONY}{DOPISEK}\n"

    sterownik, _ = _sterownik(tmp_path, f"#{GOLY}{DOPISEK}\n")
    sterownik.wznow(_sledzony())
    assert plik.read_text(encoding="utf-8") == NAPRAWIONY + "\n"
