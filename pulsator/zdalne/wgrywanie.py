"""Kroki instalacji Pulsatora przez SSH: połączenie, uv, pakiet, usługa i pierwszy odczyt."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pulsator.napisy import napisy
from pulsator.napisy.jezyk import biezacy_jezyk
from pulsator.system import Polecenia
from pulsator.wersja import DLUGOSC_COMMITA, ZrodloKodu
from pulsator.zdalne.komputery import BladKomputera
from pulsator.zdalne.pakiet import Pakiet, przygotuj_pakiet
from pulsator.zdalne.ssh import (
    WynikSsh,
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


@dataclass(frozen=True)
class Odczyt:
    """Co zdalny Pulsator powiedział o sobie po instalacji."""

    numer: str | None
    commit: str | None
    migawka: str
    ile_automatow: int


def n(klucz: str, **pola: object) -> str:
    tekst = napisy()[klucz]
    for nazwa, wartosc in pola.items():
        tekst = tekst.replace("{" + nazwa + "}", str(wartosc))
    return tekst


def opis(wynik: WynikSsh) -> str:
    if wynik.przekroczony_czas:
        return napisy()["komputer_przekroczony_czas"]
    return (wynik.stderr or wynik.stdout).strip() or f"kod {wynik.kod}"


def _sh(polecenia: Polecenia, adres: str, skrypt: str, **opcje: Any) -> WynikSsh:
    return uruchom_ssh(polecenia, adres, ["sh", "-c", skrypt], **opcje)


def z_json(wynik: WynikSsh) -> dict[str, Any] | None:
    """Słownik z ostatniej niepustej linii wydruku polecenia zakończonego kodem 0."""
    linie = wynik.stdout.strip().splitlines()
    if wynik.kod != 0 or not linie:
        return None
    try:
        dane = json.loads(linie[-1])
    except ValueError:
        return None
    return dane if isinstance(dane, dict) else None


def polacz(polecenia: Polecenia, adres: str, postep: Postep) -> str:
    """Krok 1: połączenie bez pytania o hasło i system tamtego komputera."""
    postep(n("komputer_krok_polaczenie", adres=adres))
    wynik = uruchom_ssh(polecenia, adres, ["uname", "-sm"])
    if wynik.kod == KOD_BLEDU_SSH or wynik.przekroczony_czas:
        raise BladKomputera(n("komputer_blad_polaczenia", adres=adres, opis=opis(wynik)))
    czesci = wynik.stdout.split()
    system = czesci[0] if wynik.kod == 0 and czesci else ""
    if system not in SYSTEMY:
        raise BladKomputera(n("komputer_blad_systemu", system=system or opis(wynik)))
    postep(n("komputer_krok_system", system=" ".join(czesci[:2])))
    return system


def _zapewnij_uv(polecenia: Polecenia, adres: str, postep: Postep) -> None:
    """Krok 2: uv jest albo zostaje zainstalowany oficjalnym instalatorem."""
    jest = _sh(polecenia, adres, SZUKAJ_UV)
    if jest.kod == 0:
        postep(n("komputer_krok_uv_jest", sciezka=jest.stdout.strip()))
        return
    postep(n("komputer_krok_uv_instalacja", adres=adres, instalator=ADRES_INSTALATORA_UV))
    instalacja = _sh(polecenia, adres, INSTALUJ_UV, limit_s=LIMIT_INSTALACJI_UV_S)
    jest = _sh(polecenia, adres, SZUKAJ_UV)
    if instalacja.kod != 0 or jest.kod != 0:
        raise BladKomputera(n("komputer_blad_uv", adres=adres, opis=opis(instalacja)))
    postep(n("komputer_krok_uv_zainstalowany", sciezka=jest.stdout.strip()))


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
        raise BladKomputera(n("komputer_blad_kopii", adres=adres, opis=opis(wynik)))
    return zdalny


def wgraj_pakiet(
    polecenia: Polecenia, zrodlo: ZrodloKodu, adres: str, postep: Postep, katalog: Path
) -> Pakiet:
    """Kroki 2-5: uv, pakiet z commita głównego, kopia i instalacja przez uv."""
    _zapewnij_uv(polecenia, adres, postep)
    postep(n("komputer_krok_pakiet", commit=(zrodlo.commit or "?")[:DLUGOSC_COMMITA]))
    pakiet = przygotuj_pakiet(polecenia, zrodlo, katalog)
    postep(n("komputer_krok_kopia", adres=adres))
    zdalny = _kopiuj(polecenia, adres, pakiet)
    postep(n("komputer_krok_instalacja"))
    skrypt = SCIEZKA + f'uv tool install --force "{zdalny}" && rm -f "{zdalny}"'
    wynik = _sh(polecenia, adres, skrypt, limit_s=LIMIT_INSTALACJI_S)
    if wynik.kod != 0:
        raise BladKomputera(n("komputer_blad_instalacji", adres=adres, opis=opis(wynik)))
    return pakiet


def zaloz_usluge(polecenia: Polecenia, adres: str, postep: Postep) -> None:
    """Krok 6: `pulsator zainstaluj --zdalny --jezyk <język tutaj>` na tamtym komputerze.

    Tamta usługa samego zbieracza pisze komunikaty w języku komputera głównego.
    """
    postep(n("komputer_krok_usluga"))
    argumenty = ["zainstaluj", "--zdalny", "--jezyk", biezacy_jezyk()]
    wynik = uruchom_pulsator(polecenia, adres, argumenty, limit_s=LIMIT_USLUGI_S)
    if wynik.kod != 0:
        raise BladKomputera(n("komputer_blad_uslugi", adres=adres, opis=opis(wynik)))
    for komunikat in (z_json(wynik) or {}).get("komunikaty") or []:
        postep(str(komunikat))


def usluga_nie_dziala(polecenia: Polecenia, adres: str) -> bool:
    """Prawda, gdy tamten `stan --json` mówi wprost, że usługa Pulsatora nie działa."""
    stan = z_json(uruchom_pulsator(polecenia, adres, ["stan", "--json"])) or {}
    zbieracz = stan.get("zbieracz")
    return isinstance(zbieracz, dict) and zbieracz.get("usluga_dziala") is False


def odczytaj(polecenia: Polecenia, adres: str, postep: Postep, commit: str) -> Odczyt:
    """Kroki 7-8: tamten Pulsator zgłasza oczekiwany (krótki) commit i podaje pierwszy stan."""
    postep(n("komputer_krok_wersja"))
    wynik = uruchom_pulsator(polecenia, adres, ["--version", "--json"])
    wersja = z_json(wynik)
    if wersja is None:
        raise BladKomputera(n("komputer_blad_wersji", adres=adres, opis=opis(wynik)))
    if wersja.get("commit") != commit:
        raise BladKomputera(n("komputer_blad_commita", tam=wersja.get("commit"), tutaj=commit))
    wynik = uruchom_pulsator(polecenia, adres, ["stan", "--json"])
    stan = z_json(wynik)
    if stan is None:
        raise BladKomputera(n("komputer_blad_stanu", adres=adres, opis=opis(wynik)))
    ile = len(stan.get("automaty") or [])
    postep(n("komputer_krok_stan", commit=commit, ile=ile))
    migawka = wynik.stdout.strip().splitlines()[-1]
    return Odczyt(wersja.get("numer"), wersja.get("commit"), migawka, ile)
