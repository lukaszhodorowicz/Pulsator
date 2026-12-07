"""Testy własnej nazwy komputera przy dodawaniu: API panelu i polecenie (S38, S41, S42)."""

import platform

import pytest

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.zdalne.instalacja import LIMIT_NAZWY
from pulsator.zdalne.komputery import lista_komputerow
from tests.test_komputer_dodaj import NOWY_COMMIT, Glowny, glowny  # noqa: F401
from tests.test_komputery_panel_api import aplikacja_glownego, czekaj_na_koniec
from tests.test_zdalne_api import wstaw_komputer
from tests.udawany_ssh import UdawanySsh
from tests.udawany_zdalny import przygotuj_zdalny

NAZWA = "Mac w biurze"
W_ADRESIE = "Mac%20w%20biurze"
ZA_DLUGA = "x" * (LIMIT_NAZWY + 1)


def test_S41_panel_zapisuje_komputer_pod_nazwa_z_pola(baza: Baza, udawany_ssh: UdawanySsh) -> None:
    """S41: POST /api/komputery z nazwą zapisuje komputer pod nią; spacje z brzegów znikają."""
    przygotuj_zdalny(udawany_ssh, "jan@192.0.2.10")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    odp = klient.post(
        "/api/komputery", json={"adres": "jan@192.0.2.10", "nazwa": f"  {NAZWA} "}
    )
    assert odp.status_code == 202, odp.text
    wynik = czekaj_na_koniec(klient, odp.json()["praca"])
    assert wynik["blad"] is None and wynik["komputer"] == NAZWA
    assert wynik["linie"][-1] == f"Komputer »{NAZWA}« (jan@192.0.2.10) dodany."
    zdalny = klient.get("/api/komputery").json()["komputery"][1]
    assert (zdalny["nazwa"], zdalny["adres"]) == (NAZWA, "jan@192.0.2.10")


@pytest.mark.parametrize("pusta", [None, "", "   "])
def test_S41_panel_bez_nazwy_bierze_nazwe_z_adresu(
    baza: Baza, udawany_ssh: UdawanySsh, pusta: str | None
) -> None:
    """S41: puste pole nazwy = nazwa z adresu (część po @), jak dotąd."""
    przygotuj_zdalny(udawany_ssh, "jan@mac-mini.local")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    dane = {"adres": "jan@mac-mini.local"} | ({} if pusta is None else {"nazwa": pusta})
    odp = klient.post("/api/komputery", json=dane)
    assert odp.status_code == 202, odp.text
    assert czekaj_na_koniec(klient, odp.json()["praca"])["komputer"] == "mac-mini.local"
    assert [k.nazwa for k in lista_komputerow(baza)] == ["mac-mini.local"]


def test_S42_nazwa_ze_spacja_i_polskimi_literami_przez_zaktualizuj_i_usun_w_panelu(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S42: »Zaktualizuj« i »Usuń z panelu« działają dla nazwy »Mac w biurze« i »Żółw«."""
    przygotuj_zdalny(udawany_ssh, "mac")
    wstaw_komputer(baza, NAZWA, "mac", commit="1111111")
    wstaw_komputer(baza, "Żółw", "zolw")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)

    odp = klient.post(f"/api/komputery/{W_ADRESIE}/zaktualizuj")
    assert odp.status_code == 202, odp.text
    wynik = czekaj_na_koniec(klient, odp.json()["praca"])
    assert wynik["blad"] is None and wynik["komputer"] == NAZWA
    assert wynik["linie"][-1] == f"Komputer »{NAZWA}« zaktualizowany do 936404c."

    assert klient.post(f"/api/komputery/{W_ADRESIE}/usun").json() == {"usuniety": NAZWA}
    assert klient.post("/api/komputery/%C5%BB%C3%B3%C5%82w/usun").json() == {"usuniety": "Żółw"}
    assert lista_komputerow(baza) == []


def _zle_nazwy() -> list[tuple[str, str]]:
    return [
        ("biuro/mac", "nie może zawierać znaku »/«"),
        (ZA_DLUGA, f"najwyżej {LIMIT_NAZWY} znaków"),
        (platform.node(), "tak nazywa się ten komputer"),
        ("Serwer", "Nazwę »Serwer« ma już komputer vps"),
    ]


@pytest.mark.parametrize(("nazwa", "fragment"), _zle_nazwy())
def test_S41_panel_odrzuca_zla_nazwe_bez_ssh(
    baza: Baza, udawany_ssh: UdawanySsh, nazwa: str, fragment: str
) -> None:
    """S41: nazwa z »/«, 41-znakowa, komputera głównego i zajęta dają błąd przed połączeniem."""
    wstaw_komputer(baza, "Serwer", "vps")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    odp = klient.post("/api/komputery", json={"adres": "mac", "nazwa": nazwa})
    assert odp.status_code == 400
    dane = odp.json()
    assert fragment in dane["blad"] and dane["pole"] == "nazwa"
    assert "--nazwa" not in dane["blad"]
    assert napisy()["komputer_dodaj_nazwa"] in dane["blad"]  # rada wskazuje pole okna
    assert [k.nazwa for k in lista_komputerow(baza)] == ["Serwer"]
    assert udawany_ssh.wywolania() == []


def test_S41_panel_nazwa_z_adresu_tez_podlega_zasadom(baza: Baza, udawany_ssh: UdawanySsh) -> None:
    """S41: puste pole przy adresie, którego host nazywa się jak komputer główny, daje błąd."""
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    odp = klient.post("/api/komputery", json={"adres": f"jan@{platform.node()}"})
    assert odp.status_code == 400 and odp.json()["pole"] == "nazwa"
    assert udawany_ssh.wywolania() == []


def test_S41_panel_nazwa_40_znakow_przechodzi(baza: Baza, udawany_ssh: UdawanySsh) -> None:
    przygotuj_zdalny(udawany_ssh, "vps")
    klient, _ = aplikacja_glownego(baza, udawany_ssh)
    odp = klient.post("/api/komputery", json={"adres": "vps", "nazwa": "ż" * LIMIT_NAZWY})
    assert odp.status_code == 202, odp.text
    assert czekaj_na_koniec(klient, odp.json()["praca"])["komputer"] == "ż" * LIMIT_NAZWY


def test_S38_polecenie_nazwa_ze_spacja_przez_dodaj_zaktualizuj_i_usun(glowny: Glowny) -> None:  # noqa: F811
    """S38: `--nazwa "Mac w biurze"` przechodzi przez dodaj, zaktualizuj i usun."""
    przygotuj_zdalny(glowny.ssh, "jan@mac")
    kod, wydruk, blad = glowny.komputer("dodaj", "jan@mac", "--nazwa", f" {NAZWA} ")
    assert kod == 0, blad
    assert f"Komputer »{NAZWA}« (jan@mac) dodany." in wydruk
    assert [w.nazwa for w in glowny.wpisy()] == [NAZWA]

    glowny.ustaw_commit(NOWY_COMMIT)
    kod, wydruk, blad = glowny.komputer("zaktualizuj", NAZWA)
    assert kod == 0, blad
    assert f"Komputer »{NAZWA}« zaktualizowany do {NOWY_COMMIT[:7]}." in wydruk

    kod, wydruk, blad = glowny.komputer("usun", NAZWA)
    assert kod == 0, blad
    assert f"Komputer »{NAZWA}« wypisany z listy." in wydruk and glowny.wpisy() == []


@pytest.mark.parametrize(("nazwa", "fragment"), _zle_nazwy())
def test_S38_polecenie_odrzuca_zla_nazwe_bez_ssh(glowny: Glowny, nazwa: str, fragment: str) -> None:  # noqa: F811
    """S38: te same zasady nazwy w poleceniu; rada każe podać inną przez --nazwa."""
    wstaw_komputer(glowny.baza, "Serwer", "vps")
    kod, _wydruk, blad = glowny.komputer("dodaj", "mac", "--nazwa", nazwa)
    assert kod == 1
    assert fragment in blad and "--nazwa <nazwa>" in blad
    assert napisy()["komputer_dodaj_nazwa"] not in blad
    assert [w.nazwa for w in glowny.wpisy()] == ["Serwer"]
    assert glowny.ssh.wywolania() == []
