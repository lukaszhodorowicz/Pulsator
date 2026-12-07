"""Testy API panelu dla komputerów: dodanie i aktualizacja z postępem, usunięcie (S41, S42)."""

import time
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.wersja import ZrodloKodu
from pulsator.zdalne.komputery import lista_komputerow
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, TESTOWA_WERSJA, nowy_dostep, zaloguj
from tests.test_zdalne_api import wstaw_komputer
from tests.udawany_ssh import UdawanySsh
from tests.udawany_zdalny import PoleceniaGlownego, przygotuj_zdalny

# Ten sam skrót co wersja panelu w testach: komputer po instalacji jest »aktualny«.
COMMIT = f"{TESTOWA_WERSJA.commit}0123456789abcdef0123456789abcdef0"
REPOZYTORIUM = Path("/repozytorium/glownego")


def aplikacja_glownego(baza: Baza, udawany_ssh: UdawanySsh) -> tuple[TestClient, PoleceniaGlownego]:
    """Panel komputera głównego: ssh idzie do udawanego ssh, git pakuje kod z tego repozytorium."""
    polecenia = PoleceniaGlownego(udawany_ssh.polecenia)
    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        polecenia=polecenia,
        dostep=nowy_dostep(),
        zrodlo_pakietu=lambda: ZrodloKodu("0.1.0", COMMIT, katalog=REPOZYTORIUM),
    )
    return zaloguj(TestClient(aplikacja)), polecenia


def czekaj_na_koniec(klient: TestClient, numer: str, limit_s: float = 60.0) -> dict[str, Any]:
    koniec = time.monotonic() + limit_s
    while time.monotonic() < koniec:
        dane = klient.get(f"/api/komputery/praca/{numer}").json()
        if dane["koniec"]:
            return dane
        time.sleep(0.05)
    raise AssertionError(f"praca {numer} nie skończyła się w {limit_s} s")


def test_S41_dodanie_przez_panel_pokazuje_postep_i_wpisuje_komputer(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S41: POST /api/komputery instaluje w tle, postęp idzie liniami, komputer trafia na listę."""
    zdalny = przygotuj_zdalny(udawany_ssh, "vps")
    klient, polecenia = aplikacja_glownego(baza, udawany_ssh)

    odp = klient.post("/api/komputery", json={"adres": "vps"})
    assert odp.status_code == 202, odp.text
    praca = odp.json()
    assert praca["koniec"] is False

    wynik = czekaj_na_koniec(klient, praca["praca"])
    assert wynik["blad"] is None and wynik["komputer"] == "vps"
    linie = wynik["linie"]
    assert linie[0] == "Sprawdzam połączenie SSH z vps…"
    assert any("Przygotowuję pakiet Pulsatora z commita 936404c" in linia for linia in linie)
    assert linie[-1] == "Komputer »vps« (vps) dodany."
    assert len(zdalny.uv()) == 1 and len(polecenia.git) == 1

    komputery = klient.get("/api/komputery").json()["komputery"]
    vps = komputery[1]
    assert (vps["nazwa"], vps["adres"], vps["aktualny"], vps["blad"]) == ("vps", "vps", True, None)
    stan = klient.get("/api/stan?komputer=vps").json()
    assert stan["odczyt"] == TERAZ.isoformat() and stan["teraz_panelu"] == TERAZ.isoformat()


def test_S41_blad_polaczenia_konczy_prace_slowami_z_pl_json(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S41: brak połączenia SSH kończy pracę błędem z pl.json; komputer nie trafia na listę."""
    udawany_ssh.zmien_konfig("niedostepne", ["padniety"])
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    odp = klient.post("/api/komputery", json={"adres": "padniety"})
    assert odp.status_code == 202
    wynik = czekaj_na_koniec(klient, odp.json()["praca"])
    poczatek_bledu = napisy()["komputer_blad_polaczenia"].split("{")[0]
    assert wynik["blad"].startswith(poczatek_bledu + "padniety")
    assert "Connection refused" in wynik["blad"]
    assert wynik["komputer"] is None
    assert lista_komputerow(baza) == []


def test_S41_zly_adres_i_zle_dane_odmawiaja_bez_ssh(baza: Baza, udawany_ssh: UdawanySsh) -> None:
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    zly = klient.post("/api/komputery", json={"adres": "vps; id"})
    assert zly.status_code == 400
    assert "Nieprawidłowy adres SSH »vps; id«" in zly.json()["blad"]
    assert klient.post("/api/komputery", json={"nazwa": "x"}).status_code == 400
    assert klient.post("/api/komputery", content=b"nie json").status_code == 400
    assert klient.get("/api/komputery/praca/999").status_code == 404
    assert udawany_ssh.wywolania() == []


def test_S41_druga_praca_na_ten_sam_adres_czeka_na_pierwsza(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    przygotuj_zdalny(udawany_ssh, "vps")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    pierwsza = klient.post("/api/komputery", json={"adres": "vps"})
    druga = klient.post("/api/komputery", json={"adres": "vps"})
    assert pierwsza.status_code == 202
    assert druga.status_code == 409
    assert druga.json()["blad"] == napisy()["komputer_praca_trwa"]
    czekaj_na_koniec(klient, pierwsza.json()["praca"])


def test_S42_zaktualizuj_instaluje_wersje_glownego_na_starszym(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S42: komputer ze starszym commitem po »Zaktualizuj« ma commit komputera głównego."""
    zdalny = przygotuj_zdalny(udawany_ssh, "vps")
    wstaw_komputer(baza, "vps", "vps", commit="1111111")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    assert klient.get("/api/komputery").json()["komputery"][1]["aktualny"] is False

    odp = klient.post("/api/komputery/vps/zaktualizuj")
    assert odp.status_code == 202
    wynik = czekaj_na_koniec(klient, odp.json()["praca"])
    assert wynik["blad"] is None and wynik["komputer"] == "vps"
    assert wynik["linie"][-1] == "Komputer »vps« zaktualizowany do 936404c."
    assert len(zdalny.uv()) == 1
    vps = klient.get("/api/komputery").json()["komputery"][1]
    assert (vps["commit"], vps["aktualny"]) == ("936404c", True)

    assert klient.post("/api/komputery/nie-ma/zaktualizuj").status_code == 404


def test_S42_usun_z_panelu_wypisuje_komputer_bez_ssh(baza: Baza, udawany_ssh: UdawanySsh) -> None:
    """S42: »Usuń z panelu« wypisuje komputer z listy i nie łączy się z nim."""
    wstaw_komputer(baza, "vps", "vps")
    wstaw_komputer(baza, "mac", "jan@mac")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    odp = klient.post("/api/komputery/vps/usun")
    assert odp.status_code == 200 and odp.json() == {"usuniety": "vps"}
    assert [k.nazwa for k in lista_komputerow(baza)] == ["mac"]
    brak = klient.post("/api/komputery/vps/usun")
    assert brak.status_code == 404
    assert brak.json()["blad"] == "Nie ma komputera »vps« na liście."
    assert udawany_ssh.wywolania() == []


def test_S33_trasy_komputerow_wymagaja_logowania_i_csrf(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S33: bez sesji 401, a POST bez tokenu CSRF nie zaczyna instalacji."""
    wstaw_komputer(baza, "vps", "vps")
    bez_sesji = TestClient(
        utworz_aplikacje(
            baza=baza, zegar=StalyZegar(TERAZ), polecenia=udawany_ssh.polecenia,
            dostep=nowy_dostep(),
        )
    )  # fmt: skip
    assert bez_sesji.post("/api/komputery", json={"adres": "vps"}).status_code == 401
    assert bez_sesji.get("/api/komputery/praca/1").status_code == 401
    assert bez_sesji.post("/api/komputery/vps/usun").status_code == 401
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    del klient.headers["X-CSRF-Token"]
    assert klient.post("/api/komputery/vps/usun").status_code == 403
    assert [k.nazwa for k in lista_komputerow(baza)] == ["vps"]
    assert udawany_ssh.wywolania() == []
