"""Odczyt i zapis zdalnych komputerów oraz ich migawek w tabeli `komputer`."""

import json
import platform
import sqlite3
from dataclasses import astuple, dataclass
from datetime import datetime
from typing import Any

from pulsator.baza import Baza
from pulsator.kondycja import powod_bez_danych
from pulsator.operacje import BladOperacji
from pulsator.opis_pory import przeloz_kiedy
from pulsator.wersja import Wersja
from pulsator.widok import KUBEL_MIN, NAPRZOD, WSTECZ

KOLUMNY = (
    'nazwa, adres_ssh, system, wersja, "commit", ostatni_odczyt, ostatni_blad,'
    " migawka_stanu, dodany"
)


class BladKomputera(Exception):
    """Krok pracy ze zdalnym komputerem się nie udał; treść mówi, co się stało i co zrobić."""


@dataclass(frozen=True)
class Komputer:
    """Wiersz z tabeli `komputer`: zdalny komputer i jego ostatnia migawka stanu."""

    nazwa: str
    adres_ssh: str
    system: str = ""
    wersja: str | None = None
    commit: str | None = None
    ostatni_odczyt: str | None = None
    ostatni_blad: str | None = None
    migawka_stanu: str | None = None
    dodany: str = ""


def _z_wiersza(w: sqlite3.Row) -> Komputer:
    return Komputer(
        nazwa=str(w["nazwa"]),
        adres_ssh=str(w["adres_ssh"]),
        system=str(w["system"] or ""),
        wersja=w["wersja"],
        commit=w["commit"],
        ostatni_odczyt=w["ostatni_odczyt"],
        ostatni_blad=w["ostatni_blad"],
        migawka_stanu=w["migawka_stanu"],
        dodany=str(w["dodany"] or ""),
    )


def lista_komputerow(baza: Baza) -> list[Komputer]:
    """Zdalne komputery z tabeli `komputer`, w kolejności dodania i nazwy."""
    wiersze = baza.polaczenie.execute("SELECT * FROM komputer ORDER BY dodany, nazwa").fetchall()
    return [_z_wiersza(w) for w in wiersze]


def znajdz_komputer(baza: Baza, nazwa: str) -> Komputer | None:
    """Zwraca wpis zdalnego komputera o podanej nazwie albo None."""
    w = baza.polaczenie.execute("SELECT * FROM komputer WHERE nazwa = ?", (nazwa,)).fetchone()
    return _z_wiersza(w) if w is not None else None


def komputer_po_adresie(baza: Baza, adres_ssh: str) -> Komputer | None:
    """Zwraca wpis zdalnego komputera o podanym adresie SSH albo None."""
    w = baza.polaczenie.execute(
        "SELECT * FROM komputer WHERE adres_ssh = ?", (adres_ssh,)
    ).fetchone()
    return _z_wiersza(w) if w is not None else None


def zapisz_komputer(baza: Baza, k: Komputer, zamiast: str | None = None) -> None:
    """Zapisuje komputer; `zamiast` to dotychczasowa nazwa wpisu, który ten zapis zastępuje."""
    with baza.polaczenie:
        if zamiast and zamiast != k.nazwa:
            baza.polaczenie.execute("DELETE FROM komputer WHERE nazwa = ?", (zamiast,))
        baza.polaczenie.execute(
            f"INSERT OR REPLACE INTO komputer ({KOLUMNY}) VALUES ({'?, ' * 8}?)", astuple(k)
        )


def usun_komputer(baza: Baza, nazwa: str) -> None:
    """Wypisuje zdalny komputer z tabeli `komputer`."""
    with baza.polaczenie:
        baza.polaczenie.execute("DELETE FROM komputer WHERE nazwa = ?", (nazwa,))


def zapisz_odczyt(
    baza: Baza,
    nazwa: str,
    migawka_stanu: str,
    odczyt: str,
    *,
    system: str | None = None,
    wersja: str | None = None,
    commit: str | None = None,
) -> None:
    """Zapisuje udaną migawkę stanu, chwilę odczytu i czyści ostatni błąd."""
    aktualny = znajdz_komputer(baza, nazwa)
    if aktualny is None:
        return
    nowy_system = system if system else aktualny.system
    nowa_wersja = wersja if wersja is not None else aktualny.wersja
    nowy_commit = commit if commit is not None else aktualny.commit
    with baza.polaczenie:
        baza.polaczenie.execute(
            'UPDATE komputer SET system = ?, wersja = ?, "commit" = ?,'
            " ostatni_odczyt = ?, ostatni_blad = NULL, migawka_stanu = ?"
            " WHERE nazwa = ?",
            (nowy_system, nowa_wersja, nowy_commit, odczyt, migawka_stanu, nazwa),
        )


def zapisz_blad(baza: Baza, nazwa: str, blad: str) -> None:
    """Zapisuje ostatni błąd zdalnego komputera, zostawiając poprzednią migawkę i odczyt."""
    with baza.polaczenie:
        baza.polaczenie.execute(
            "UPDATE komputer SET ostatni_blad = ? WHERE nazwa = ?",
            (blad, nazwa),
        )


def rozpoznaj_komputer(baza: Baza, nazwa: str | None) -> Komputer | None:
    """None dla lokalnego/głównego komputera, Komputer dla zdalnego, inaczej BladOperacji 404."""
    if not nazwa:
        return None
    zdalny = znajdz_komputer(baza, nazwa)
    if zdalny is not None:
        return zdalny
    if nazwa == platform.node():
        return None
    raise BladOperacji.z_klucza("nieznany_komputer", 404)


def _migawka(komputer: Komputer) -> dict[str, Any] | None:
    if not komputer.migawka_stanu:
        return None
    try:
        dane = json.loads(komputer.migawka_stanu)
    except ValueError:
        return None
    return dane if isinstance(dane, dict) else None


def nie_zbiera(komputer: Komputer, teraz: datetime) -> bool:
    """Prawda, gdy ostatni błąd to »tamten Pulsator nie zbiera danych«, a nie brak połączenia."""
    dane = _migawka(komputer)
    if not komputer.ostatni_blad or dane is None:
        return False
    return komputer.ostatni_blad == powod_bez_danych(dane, teraz)


def usluga_nie_dziala(komputer: Komputer) -> bool:
    """Prawda, gdy ostatnia migawka mówi wprost, że usługa Pulsatora tam nie działa."""
    zbieracz = (_migawka(komputer) or {}).get("zbieracz")
    return isinstance(zbieracz, dict) and zbieracz.get("usluga_dziala") is False


def komputery_do_panelu(baza: Baza, teraz: datetime, wersja_glowna: Wersja) -> list[dict[str, Any]]:
    """Lista komputerów dla GET /api/komputery; główny (platform.node()) zawsze pierwszy."""
    glowny: dict[str, Any] = {
        "nazwa": platform.node(),
        "glowny": True,
        "system": platform.system(),
        "wersja": wersja_glowna.numer,
        "commit": wersja_glowna.commit,
        "aktualny": True,
        "ostatni_odczyt": teraz.isoformat(),
        "blad": None,
    }
    zdalne = [
        {
            "nazwa": k.nazwa,
            "adres": k.adres_ssh,
            "glowny": False,
            "system": k.system,
            "wersja": k.wersja,
            "commit": k.commit,
            "aktualny": bool(wersja_glowna.commit and k.commit == wersja_glowna.commit),
            "ostatni_odczyt": k.ostatni_odczyt,
            "blad": k.ostatni_blad,
            "nie_zbiera": nie_zbiera(k, teraz),
            "usluga_nie_dziala": usluga_nie_dziala(k),
        }
        for k in lista_komputerow(baza)
    ]
    return [glowny, *zdalne]


def stan_z_migawki(komputer: Komputer, teraz: datetime) -> dict[str, Any]:
    """Buduje odpowiedź GET /api/stan?komputer=X z zapisanej migawki (bez SSH)."""
    dane = _migawka(komputer)
    if dane is None:
        dane = {
            "teraz": teraz.isoformat(),
            "strefa": None,
            "maszyna": komputer.nazwa,
            "system": komputer.system,
            "automaty": [],
            "schowane": [],
            "grupy": [],
            "skille": [],
            "kubel_min": KUBEL_MIN,
            "wstecz": WSTECZ,
            "naprzod": NAPRZOD,
            "wersja": {
                "numer": komputer.wersja,
                "commit": komputer.commit,
                "data": None,
                "adres": None,
                "start_panelu": None,
            },
        }
    return {
        **przeloz_kiedy(dane),
        "odczyt": komputer.ostatni_odczyt,
        "blad": komputer.ostatni_blad,
        "nie_zbiera": nie_zbiera(komputer, teraz),
        "teraz_panelu": teraz.isoformat(),
    }
