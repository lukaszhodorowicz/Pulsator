"""Schemat bazy SQLite Pulsatora i zapytania, których Baza używa w kilku miejscach."""

import sqlite3
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from pulsator.model import Przebieg

SCHEMAT = """
CREATE TABLE IF NOT EXISTS maszyna (nazwa TEXT PRIMARY KEY, system TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS grupa (nazwa TEXT PRIMARY KEY, kolejnosc INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS automat (
    id TEXT PRIMARY KEY, maszyna TEXT NOT NULL, zrodlo TEXT NOT NULL, nazwa TEXT NOT NULL,
    polecenie TEXT NOT NULL, harmonogram_slowami TEXT NOT NULL DEFAULT '',
    rodzaj TEXT NOT NULL DEFAULT 'porowy', grupa TEXT NOT NULL DEFAULT 'Inne',
    grupa_uzytkownika INTEGER NOT NULL DEFAULT 0,
    schowany INTEGER NOT NULL DEFAULT 0, wstrzymany INTEGER NOT NULL DEFAULT 0,
    sledzony INTEGER NOT NULL DEFAULT 0, poziom_zgody TEXT NOT NULL DEFAULT 'auto',
    skill TEXT, co_ma_zrobic TEXT, opis TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS przebieg (
    id INTEGER PRIMARY KEY AUTOINCREMENT, automat_id TEXT NOT NULL REFERENCES automat(id),
    start TEXT NOT NULL, wynik TEXT NOT NULL, koniec TEXT, kod INTEGER, czas_s REAL,
    powod TEXT, koniec_wydruku TEXT, pochodzenie TEXT NOT NULL DEFAULT 'zrodlo'
);
CREATE INDEX IF NOT EXISTS przebieg_automat_start ON przebieg(automat_id, start);
CREATE TABLE IF NOT EXISTS termin (
    automat_id TEXT NOT NULL, chwila TEXT NOT NULL, PRIMARY KEY (automat_id, chwila)
);
CREATE TABLE IF NOT EXISTS stan_uslugi (
    automat_id TEXT PRIMARY KEY, stan TEXT NOT NULL, od TEXT, restarty INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ustawienia (klucz TEXT PRIMARY KEY, wartosc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sledzenie_cron (
    automat_id TEXT PRIMARY KEY, oryginalny_wiersz TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS komputer (
    nazwa TEXT PRIMARY KEY,
    adres_ssh TEXT NOT NULL,
    system TEXT NOT NULL DEFAULT '',
    wersja TEXT,
    "commit" TEXT,
    ostatni_odczyt TEXT,
    ostatni_blad TEXT,
    migawka_stanu TEXT,
    dodany TEXT NOT NULL DEFAULT ''
);
"""

POLA_PRZEBIEGU = "koniec, kod, czas_s, powod, koniec_wydruku"
NOWA_GRUPA = (
    "INSERT OR IGNORE INTO grupa (nazwa, kolejnosc)"
    " VALUES (?, (SELECT COALESCE(MAX(kolejnosc), 0) + 1 FROM grupa))"
)
ZNANE_STARTY = f"SELECT id, start, wynik, {POLA_PRZEBIEGU} FROM przebieg WHERE automat_id = ?"
ZNANE_STARTY += " AND start >= ?"
WSTAW = (
    f"INSERT INTO przebieg (automat_id, start, wynik, {POLA_PRZEBIEGU}, pochodzenie)"
    f" VALUES ({'?, ' * 8}?)"
)
ZAKONCZ = (
    "UPDATE przebieg SET wynik = ?, koniec = ?, kod = ?, czas_s = ?, powod = ?,"
    " koniec_wydruku = ? WHERE id = ?"
)


@lru_cache(maxsize=1 << 16)
def iso_utc(chwila: datetime) -> str:
    """Chwila w UTC, żeby porównania tekstów w SQLite szły zgodnie z czasem."""
    return chwila.astimezone(UTC).isoformat() if chwila.tzinfo else chwila.isoformat()


def wartosci_przebiegu(p: Przebieg) -> tuple[Any, ...]:
    koniec = iso_utc(p.koniec) if p.koniec else None
    return (p.wynik, koniec, p.kod, p.czas_s, p.powod, p.koniec_wydruku)


def wiersz_przebiegu(w: sqlite3.Row) -> Przebieg:
    return Przebieg(
        automat_id=w["automat_id"],
        start=datetime.fromisoformat(w["start"]),
        wynik=w["wynik"],
        koniec=datetime.fromisoformat(w["koniec"]) if w["koniec"] else None,
        kod=w["kod"],
        czas_s=w["czas_s"],
        powod=w["powod"],
        koniec_wydruku=w["koniec_wydruku"],
        pochodzenie=w["pochodzenie"],
    )
