"""Dodawanie, aktualizacja i usuwanie zdalnego komputera: instalacja Pulsatora przez SSH."""

import platform
import tempfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.schemat import iso_utc
from pulsator.system import Polecenia
from pulsator.wersja import DLUGOSC_COMMITA, ZrodloKodu
from pulsator.zdalne import komputery
from pulsator.zdalne.komputery import BladKomputera, Komputer
from pulsator.zdalne.ssh import BladAdresuSsh, sprawdz_adres, uruchom_pulsator
from pulsator.zdalne.wgrywanie import (
    ADRES_INSTALATORA_UV,
    LIMIT_USLUGI_S,
    Odczyt,
    Postep,
    n,
    odczytaj,
    opis,
    polacz,
    usluga_nie_dziala,
    wgraj_pakiet,
    z_json,
    zaloz_usluge,
)

__all__ = ["ADRES_INSTALATORA_UV", "LIMIT_NAZWY", "dodaj", "ustal_nazwe", "usun", "zaktualizuj"]
LIMIT_NAZWY = 40


def _zapisz(
    baza: Baza, teraz: str, wpis: Komputer, zamiast: str | None, system: str, odczyt: Odczyt
) -> Komputer:
    nowy = replace(
        wpis,
        system=system,
        wersja=odczyt.numer,
        commit=odczyt.commit,
        ostatni_odczyt=teraz,
        ostatni_blad=None,
        migawka_stanu=odczyt.migawka,
        dodany=wpis.dodany or teraz,
    )
    komputery.zapisz_komputer(baza, nowy, zamiast)
    return nowy


def _zainstaluj(
    baza: Baza,
    polecenia: Polecenia,
    teraz: str,
    zrodlo: ZrodloKodu,
    wpis: Komputer,
    zamiast: str | None,
    postep: Postep,
    system: str,
) -> Komputer:
    adres = wpis.adres_ssh
    with tempfile.TemporaryDirectory(prefix="pulsator-pakiet-") as katalog:
        pakiet = wgraj_pakiet(polecenia, zrodlo, adres, postep, Path(katalog))
    zaloz_usluge(polecenia, adres, postep)
    odczyt = odczytaj(polecenia, adres, postep, pakiet.krotki_commit)
    return _zapisz(baza, teraz, wpis, zamiast, system, odczyt)


def nazwa_z_adresu(adres: str) -> str:
    return adres.rsplit("@", 1)[-1]


def ustal_nazwe(baza: Baza, adres: str, nazwa: str | None, z_panelu: bool = False) -> str:
    """Nazwa komputera pod adresem: podana, dotychczasowa albo z adresu; pilnuje zasad nazwy."""
    stary = komputery.komputer_po_adresie(baza, adres)
    nazwa = (nazwa or "").strip() or (stary.nazwa if stary else nazwa_z_adresu(adres))
    rada = napisy()["komputer_nazwa_rada_panel" if z_panelu else "komputer_nazwa_rada"]
    zajety = komputery.znajdz_komputer(baza, nazwa)
    if len(nazwa) > LIMIT_NAZWY:
        klucz, pola = "komputer_nazwa_dluga", {"limit": LIMIT_NAZWY, "ile": len(nazwa)}
    elif "/" in nazwa:
        klucz, pola = "komputer_nazwa_ukosnik", {}
    elif nazwa == platform.node():
        klucz, pola = "komputer_nazwa_glownego", {}
    elif zajety is not None and zajety.adres_ssh != adres:
        klucz, pola = "komputer_nazwa_zajeta", {"adres": zajety.adres_ssh}
    else:
        return nazwa
    raise BladKomputera(n(klucz, rada=rada, **pola, nazwa=nazwa))


def dodaj(
    baza: Baza,
    polecenia: Polecenia,
    teraz: datetime,
    zrodlo: ZrodloKodu,
    adres: str,
    nazwa: str | None,
    postep: Postep,
    z_panelu: bool = False,
) -> Komputer:
    """Instaluje Pulsatora pod adresem SSH i zapisuje komputer; ten sam adres nie dubluje wpisu."""
    try:
        sprawdz_adres(adres)
    except BladAdresuSsh as e:
        raise BladKomputera(n("komputer_blad_adresu", adres=adres)) from e
    if not zrodlo.commit:
        raise BladKomputera(napisy()["komputer_brak_commita"])
    stary = komputery.komputer_po_adresie(baza, adres)
    nazwa = ustal_nazwe(baza, adres, nazwa, z_panelu)
    system = polacz(polecenia, adres, postep)
    wpis = replace(stary, nazwa=nazwa) if stary else Komputer(nazwa, adres)
    nowy = _zainstaluj(
        baza,
        polecenia,
        iso_utc(teraz),
        zrodlo,
        wpis,
        stary.nazwa if stary else None,
        postep,
        system,
    )
    postep(n("komputer_dodany", nazwa=nazwa, adres=adres))
    return nowy


def _znany(baza: Baza, nazwa: str) -> Komputer:
    wpis = komputery.znajdz_komputer(baza, nazwa)
    if wpis is None:
        raise BladKomputera(n("komputer_nieznany", nazwa=nazwa))
    return wpis


def zaktualizuj(
    baza: Baza,
    polecenia: Polecenia,
    teraz: datetime,
    zrodlo: ZrodloKodu,
    nazwa: str,
    postep: Postep,
) -> Komputer:
    """Ta sama droga co dodanie, gdy commit tamtego komputera różni się od tutejszego.

    Przy tym samym commicie i niedziałającej tam usłudze zakłada samą usługę od nowa.
    """
    wpis = _znany(baza, nazwa)
    if not zrodlo.commit:
        raise BladKomputera(napisy()["komputer_brak_commita"])
    tutaj = zrodlo.commit[:DLUGOSC_COMMITA]
    system = polacz(polecenia, wpis.adres_ssh, postep)
    wersja = z_json(uruchom_pulsator(polecenia, wpis.adres_ssh, ["--version", "--json"]))
    tam = wersja.get("commit") if wersja else None
    if tam == tutaj:
        if not usluga_nie_dziala(polecenia, wpis.adres_ssh):
            postep(n("komputer_aktualny", nazwa=nazwa, commit=tutaj))
            return wpis
        postep(n("komputer_krok_naprawa_uslugi", nazwa=nazwa, commit=tutaj))
        zaloz_usluge(polecenia, wpis.adres_ssh, postep)
        odczyt = odczytaj(polecenia, wpis.adres_ssh, postep, tutaj)
        nowy = _zapisz(baza, iso_utc(teraz), wpis, None, system, odczyt)
        postep(n("komputer_usluga_zalozona", nazwa=nazwa))
        return nowy
    brak = napisy()["wersja_commit_nieznany"]
    postep(n("komputer_krok_aktualizacja", nazwa=nazwa, tam=tam or brak, tutaj=tutaj))
    nowy = _zainstaluj(baza, polecenia, iso_utc(teraz), zrodlo, wpis, None, postep, system)
    postep(n("komputer_zaktualizowany", nazwa=nazwa, commit=tutaj))
    return nowy


def usun(baza: Baza, polecenia: Polecenia, nazwa: str, odinstaluj: bool, postep: Postep) -> None:
    """Wypisuje komputer z tabeli; z `odinstaluj` najpierw usuwa tam usługę (dane zostają)."""
    wpis = _znany(baza, nazwa)
    if odinstaluj:
        postep(n("komputer_krok_odinstalowanie", adres=wpis.adres_ssh))
        wynik = uruchom_pulsator(polecenia, wpis.adres_ssh, ["odinstaluj"], limit_s=LIMIT_USLUGI_S)
        if wynik.kod != 0:
            raise BladKomputera(n("komputer_blad_odinstalowania", nazwa=nazwa, opis=opis(wynik)))
        for linia in wynik.stdout.splitlines():  # wydruk porządków z tamtego komputera (S48)
            if linia.strip():
                postep(linia)
        postep(n("komputer_odinstalowany", adres=wpis.adres_ssh))
    komputery.usun_komputer(baza, nazwa)
    postep(n("komputer_usuniety", nazwa=nazwa))
