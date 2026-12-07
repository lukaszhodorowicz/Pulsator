"""Dodawanie, aktualizacja i usuwanie zdalnego komputera: instalacja Pulsatora przez SSH."""

import json
import platform
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.schemat import iso_utc
from pulsator.system import Polecenia
from pulsator.wersja import DLUGOSC_COMMITA, ZrodloKodu
from pulsator.zdalne import komputery
from pulsator.zdalne.komputery import BladKomputera, Komputer
from pulsator.zdalne.pakiet import Pakiet, przygotuj_pakiet
from pulsator.zdalne.ssh import (
    BladAdresuSsh,
    WynikSsh,
    sprawdz_adres,
    uruchom_pulsator,
    uruchom_ssh,
)

Postep = Callable[[str], None]
SYSTEMY = ("Linux", "Darwin")
KOD_BLEDU_SSH = 255
ADRES_INSTALATORA_UV = "https://astral.sh/uv/install.sh"
SCIEZKA = 'PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"; export PATH; '
SZUKAJ_UV = SCIEZKA + "command -v uv"
INSTALUJ_UV = (
    f"if command -v curl >/dev/null 2>&1; then curl -LsSf {ADRES_INSTALATORA_UV} | sh; "
    f"else wget -qO- {ADRES_INSTALATORA_UV} | sh; fi"
)
KATALOG_PAKIETU = "$HOME/.cache/pulsator"
LIMIT_INSTALACJI_UV_S = 300.0
LIMIT_KOPII_S = 300.0
LIMIT_INSTALACJI_S = 900.0
LIMIT_USLUGI_S = 120.0
LIMIT_NAZWY = 40


@dataclass(frozen=True)
class Odczyt:
    """Co zdalny Pulsator powiedział o sobie po instalacji."""

    numer: str | None
    commit: str | None
    migawka: str
    ile_automatow: int


def _n(klucz: str, **pola: object) -> str:
    tekst = napisy()[klucz]
    for nazwa, wartosc in pola.items():
        tekst = tekst.replace("{" + nazwa + "}", str(wartosc))
    return tekst


def _opis(wynik: WynikSsh) -> str:
    if wynik.przekroczony_czas:
        return napisy()["komputer_przekroczony_czas"]
    return (wynik.stderr or wynik.stdout).strip() or f"kod {wynik.kod}"


def _sh(polecenia: Polecenia, adres: str, skrypt: str, **opcje: Any) -> WynikSsh:
    return uruchom_ssh(polecenia, adres, ["sh", "-c", skrypt], **opcje)


def _json(wynik: WynikSsh) -> dict[str, Any] | None:
    """Słownik z ostatniej niepustej linii wydruku polecenia zakończonego kodem 0."""
    linie = wynik.stdout.strip().splitlines()
    if wynik.kod != 0 or not linie:
        return None
    try:
        dane = json.loads(linie[-1])
    except ValueError:
        return None
    return dane if isinstance(dane, dict) else None


def _polacz(polecenia: Polecenia, adres: str, postep: Postep) -> str:
    """Krok 1: połączenie bez pytania o hasło i system tamtego komputera."""
    postep(_n("komputer_krok_polaczenie", adres=adres))
    wynik = uruchom_ssh(polecenia, adres, ["uname", "-sm"])
    if wynik.kod == KOD_BLEDU_SSH or wynik.przekroczony_czas:
        raise BladKomputera(_n("komputer_blad_polaczenia", adres=adres, opis=_opis(wynik)))
    czesci = wynik.stdout.split()
    system = czesci[0] if wynik.kod == 0 and czesci else ""
    if system not in SYSTEMY:
        raise BladKomputera(_n("komputer_blad_systemu", system=system or _opis(wynik)))
    postep(_n("komputer_krok_system", system=" ".join(czesci[:2])))
    return system


def _zapewnij_uv(polecenia: Polecenia, adres: str, postep: Postep) -> None:
    """Krok 2: uv jest albo zostaje zainstalowany oficjalnym instalatorem."""
    jest = _sh(polecenia, adres, SZUKAJ_UV)
    if jest.kod == 0:
        postep(_n("komputer_krok_uv_jest", sciezka=jest.stdout.strip()))
        return
    postep(_n("komputer_krok_uv_instalacja", adres=adres, instalator=ADRES_INSTALATORA_UV))
    instalacja = _sh(polecenia, adres, INSTALUJ_UV, limit_s=LIMIT_INSTALACJI_UV_S)
    jest = _sh(polecenia, adres, SZUKAJ_UV)
    if instalacja.kod != 0 or jest.kod != 0:
        raise BladKomputera(_n("komputer_blad_uv", adres=adres, opis=_opis(instalacja)))
    postep(_n("komputer_krok_uv_zainstalowany", sciezka=jest.stdout.strip()))


def _kopiuj(polecenia: Polecenia, adres: str, pakiet: Pakiet) -> str:
    """Wysyła archiwum na standardowe wejście ssh; zwraca ścieżkę pliku na tamtym komputerze."""
    zdalny = f"{KATALOG_PAKIETU}/{pakiet.plik.name}"
    dane = pakiet.plik.read_bytes()
    skrypt = f'mkdir -p "{KATALOG_PAKIETU}" && cat > "{zdalny}" && wc -c < "{zdalny}"'
    # latin-1 odwzorowuje każdy bajt na jeden znak, więc archiwum dociera bez zmian.
    wynik = _sh(
        polecenia,
        adres,
        skrypt,
        wejscie=dane.decode("latin-1"),
        kodowanie="latin-1",
        limit_s=LIMIT_KOPII_S,
    )
    if wynik.kod != 0 or wynik.stdout.strip() != str(len(dane)):
        raise BladKomputera(_n("komputer_blad_kopii", adres=adres, opis=_opis(wynik)))
    return zdalny


def _wgraj(
    polecenia: Polecenia, zrodlo: ZrodloKodu, adres: str, postep: Postep, katalog: Path
) -> Odczyt:
    """Kroki 2-8: uv, pakiet, kopia, instalacja, usługa, zgodność commita i pierwszy stan."""
    _zapewnij_uv(polecenia, adres, postep)
    postep(_n("komputer_krok_pakiet", commit=(zrodlo.commit or "?")[:DLUGOSC_COMMITA]))
    pakiet = przygotuj_pakiet(polecenia, zrodlo, katalog)
    postep(_n("komputer_krok_kopia", adres=adres))
    zdalny = _kopiuj(polecenia, adres, pakiet)
    postep(_n("komputer_krok_instalacja"))
    skrypt = SCIEZKA + f'uv tool install --force "{zdalny}" && rm -f "{zdalny}"'
    wynik = _sh(polecenia, adres, skrypt, limit_s=LIMIT_INSTALACJI_S)
    if wynik.kod != 0:
        raise BladKomputera(_n("komputer_blad_instalacji", adres=adres, opis=_opis(wynik)))
    postep(_n("komputer_krok_usluga"))
    wynik = uruchom_pulsator(polecenia, adres, ["zainstaluj", "--zdalny"], limit_s=LIMIT_USLUGI_S)
    if wynik.kod != 0:
        raise BladKomputera(_n("komputer_blad_uslugi", adres=adres, opis=_opis(wynik)))
    for komunikat in (_json(wynik) or {}).get("komunikaty") or []:
        postep(str(komunikat))
    postep(_n("komputer_krok_wersja"))
    wynik = uruchom_pulsator(polecenia, adres, ["--version", "--json"])
    wersja = _json(wynik)
    if wersja is None:
        raise BladKomputera(_n("komputer_blad_wersji", adres=adres, opis=_opis(wynik)))
    if wersja.get("commit") != pakiet.krotki_commit:
        raise BladKomputera(
            _n("komputer_blad_commita", tam=wersja.get("commit"), tutaj=pakiet.krotki_commit)
        )
    wynik = uruchom_pulsator(polecenia, adres, ["stan", "--json"])
    stan = _json(wynik)
    if stan is None:
        raise BladKomputera(_n("komputer_blad_stanu", adres=adres, opis=_opis(wynik)))
    ile = len(stan.get("automaty") or [])
    postep(_n("komputer_krok_stan", commit=pakiet.krotki_commit, ile=ile))
    migawka = wynik.stdout.strip().splitlines()[-1]
    return Odczyt(wersja.get("numer"), wersja.get("commit"), migawka, ile)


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
    with tempfile.TemporaryDirectory(prefix="pulsator-pakiet-") as katalog:
        odczyt = _wgraj(polecenia, zrodlo, wpis.adres_ssh, postep, Path(katalog))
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
    raise BladKomputera(_n(klucz, rada=rada, **pola, nazwa=nazwa))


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
        raise BladKomputera(_n("komputer_blad_adresu", adres=adres)) from e
    if not zrodlo.commit:
        raise BladKomputera(napisy()["komputer_brak_commita"])
    stary = komputery.komputer_po_adresie(baza, adres)
    nazwa = ustal_nazwe(baza, adres, nazwa, z_panelu)
    system = _polacz(polecenia, adres, postep)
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
    postep(_n("komputer_dodany", nazwa=nazwa, adres=adres))
    return nowy


def _znany(baza: Baza, nazwa: str) -> Komputer:
    wpis = komputery.znajdz_komputer(baza, nazwa)
    if wpis is None:
        raise BladKomputera(_n("komputer_nieznany", nazwa=nazwa))
    return wpis


def zaktualizuj(
    baza: Baza,
    polecenia: Polecenia,
    teraz: datetime,
    zrodlo: ZrodloKodu,
    nazwa: str,
    postep: Postep,
) -> Komputer:
    """Ta sama droga co dodanie, gdy commit tamtego komputera różni się od tutejszego."""
    wpis = _znany(baza, nazwa)
    if not zrodlo.commit:
        raise BladKomputera(napisy()["komputer_brak_commita"])
    tutaj = zrodlo.commit[:DLUGOSC_COMMITA]
    system = _polacz(polecenia, wpis.adres_ssh, postep)
    wersja = _json(uruchom_pulsator(polecenia, wpis.adres_ssh, ["--version", "--json"]))
    tam = wersja.get("commit") if wersja else None
    if tam == tutaj:
        postep(_n("komputer_aktualny", nazwa=nazwa, commit=tutaj))
        return wpis
    brak = napisy()["wersja_commit_nieznany"]
    postep(_n("komputer_krok_aktualizacja", nazwa=nazwa, tam=tam or brak, tutaj=tutaj))
    nowy = _zainstaluj(baza, polecenia, iso_utc(teraz), zrodlo, wpis, None, postep, system)
    postep(_n("komputer_zaktualizowany", nazwa=nazwa, commit=tutaj))
    return nowy


def usun(baza: Baza, polecenia: Polecenia, nazwa: str, odinstaluj: bool, postep: Postep) -> None:
    """Wypisuje komputer z tabeli; z `odinstaluj` najpierw usuwa tam usługę (dane zostają)."""
    wpis = _znany(baza, nazwa)
    if odinstaluj:
        postep(_n("komputer_krok_odinstalowanie", adres=wpis.adres_ssh))
        wynik = uruchom_pulsator(polecenia, wpis.adres_ssh, ["odinstaluj"], limit_s=LIMIT_USLUGI_S)
        if wynik.kod != 0:
            raise BladKomputera(_n("komputer_blad_odinstalowania", nazwa=nazwa, opis=_opis(wynik)))
        postep(_n("komputer_odinstalowany", adres=wpis.adres_ssh))
    komputery.usun_komputer(baza, nazwa)
    postep(_n("komputer_usuniety", nazwa=nazwa))
