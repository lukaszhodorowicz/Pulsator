"""Baza SQLite Pulsatora w katalogu danych użytkownika; schemat zakładany przy starcie."""

import os
import sqlite3
from dataclasses import astuple, fields
from datetime import datetime
from pathlib import Path
from typing import Any

from pulsator.model import Automat, Przebieg

SCHEMAT = """
CREATE TABLE IF NOT EXISTS maszyna (
    nazwa TEXT PRIMARY KEY, system TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS grupa (
    nazwa TEXT PRIMARY KEY, kolejnosc INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS automat (
    id TEXT PRIMARY KEY, maszyna TEXT NOT NULL, zrodlo TEXT NOT NULL, nazwa TEXT NOT NULL,
    polecenie TEXT NOT NULL, harmonogram_slowami TEXT NOT NULL DEFAULT '',
    rodzaj TEXT NOT NULL DEFAULT 'porowy', grupa TEXT NOT NULL DEFAULT 'Inne',
    grupa_uzytkownika INTEGER NOT NULL DEFAULT 0,
    schowany INTEGER NOT NULL DEFAULT 0, wstrzymany INTEGER NOT NULL DEFAULT 0,
    sledzony INTEGER NOT NULL DEFAULT 0, poziom_zgody TEXT NOT NULL DEFAULT 'auto',
    skill TEXT, co_ma_zrobic TEXT
);
CREATE TABLE IF NOT EXISTS przebieg (
    id INTEGER PRIMARY KEY AUTOINCREMENT, automat_id TEXT NOT NULL REFERENCES automat(id),
    start TEXT NOT NULL, wynik TEXT NOT NULL, koniec TEXT, kod INTEGER, czas_s REAL,
    powod TEXT, koniec_wydruku TEXT
);
CREATE INDEX IF NOT EXISTS przebieg_automat_start ON przebieg(automat_id, start);
CREATE TABLE IF NOT EXISTS ustawienia (
    klucz TEXT PRIMARY KEY, wartosc TEXT NOT NULL
);
"""

POLA_AUTOMATU = [p.name for p in fields(Automat)]
LOGICZNE = {"schowany", "wstrzymany", "sledzony", "grupa_uzytkownika"}


def domyslna_sciezka() -> Path:
    """Plik bazy w katalogu danych użytkownika (XDG_DATA_HOME, APPDATA albo ~/.local/share)."""
    katalog = os.environ.get("XDG_DATA_HOME") or os.environ.get("APPDATA")
    baza = Path(katalog) if katalog else Path.home() / ".local" / "share"
    return baza / "pulsator" / "pulsator.sqlite"


class Baza:
    def __init__(self, sciezka: Path | None = None) -> None:
        self.sciezka = sciezka or domyslna_sciezka()
        self.sciezka.parent.mkdir(parents=True, exist_ok=True)
        self.polaczenie = sqlite3.connect(self.sciezka, check_same_thread=False)
        self.polaczenie.row_factory = sqlite3.Row
        self.polaczenie.executescript(SCHEMAT)
        self._uzupelnij_kolumny()

    def _uzupelnij_kolumny(self) -> None:
        kolumny = {w["name"] for w in self.polaczenie.execute("PRAGMA table_info(automat)")}
        if "grupa_uzytkownika" not in kolumny:
            with self.polaczenie:
                self.polaczenie.execute(
                    "ALTER TABLE automat ADD COLUMN grupa_uzytkownika INTEGER NOT NULL DEFAULT 0"
                )

    def zamknij(self) -> None:
        self.polaczenie.close()

    def tabele(self) -> set[str]:
        wiersze = self.polaczenie.execute("SELECT name FROM sqlite_master WHERE type='table'")
        return {w["name"] for w in wiersze}

    def zapisz_automat(self, automat: Automat) -> None:
        znaki = ", ".join("?" for _ in POLA_AUTOMATU)
        with self.polaczenie:
            self.polaczenie.execute(
                f"INSERT OR REPLACE INTO automat ({', '.join(POLA_AUTOMATU)}) VALUES ({znaki})",
                astuple(automat),
            )

    def automat(self, automat_id: str) -> Automat | None:
        w = self.polaczenie.execute("SELECT * FROM automat WHERE id = ?", (automat_id,)).fetchone()
        return Automat(**self._pola_automatu(w)) if w else None

    def automaty(self) -> list[Automat]:
        wiersze = self.polaczenie.execute("SELECT * FROM automat ORDER BY grupa, nazwa")
        return [Automat(**self._pola_automatu(w)) for w in wiersze]

    def dodaj_grupe(self, nazwa: str) -> None:
        with self.polaczenie:
            self.polaczenie.execute(
                "INSERT OR IGNORE INTO grupa (nazwa, kolejnosc) "
                "VALUES (?, (SELECT COALESCE(MAX(kolejnosc), 0) + 1 FROM grupa))",
                (nazwa,),
            )

    def grupy(self) -> list[str]:
        wiersze = self.polaczenie.execute("SELECT nazwa FROM grupa ORDER BY kolejnosc, nazwa")
        return [str(w["nazwa"]) for w in wiersze]

    def ustaw_grupe(self, automat_id: str, grupa: str) -> Automat | None:
        if self.automat(automat_id) is None:
            return None
        with self.polaczenie:
            self.polaczenie.execute(
                "INSERT OR IGNORE INTO grupa (nazwa, kolejnosc) "
                "VALUES (?, (SELECT COALESCE(MAX(kolejnosc), 0) + 1 FROM grupa))",
                (grupa,),
            )
            self.polaczenie.execute(
                "UPDATE automat SET grupa = ?, grupa_uzytkownika = 1 WHERE id = ?",
                (grupa, automat_id),
            )
        return self.automat(automat_id)

    def ustaw_schowany(self, automat_id: str, schowany: bool) -> Automat | None:
        if self.automat(automat_id) is None:
            return None
        with self.polaczenie:
            self.polaczenie.execute(
                "UPDATE automat SET schowany = ? WHERE id = ?",
                (int(schowany), automat_id),
            )
        return self.automat(automat_id)

    @staticmethod
    def _pola_automatu(w: sqlite3.Row) -> dict[str, Any]:
        return {k: bool(w[k]) if k in LOGICZNE else w[k] for k in POLA_AUTOMATU}

    def dodaj_przebieg(self, przebieg: Przebieg) -> None:
        with self.polaczenie:
            self.polaczenie.execute(
                "INSERT INTO przebieg (automat_id, start, wynik, koniec, kod, czas_s, powod,"
                " koniec_wydruku) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    przebieg.automat_id,
                    przebieg.start.isoformat(),
                    przebieg.wynik,
                    przebieg.koniec.isoformat() if przebieg.koniec else None,
                    przebieg.kod,
                    przebieg.czas_s,
                    przebieg.powod,
                    przebieg.koniec_wydruku,
                ),
            )

    def przebiegi(self, automat_id: str, od: datetime | None = None) -> list[Przebieg]:
        zapytanie = "SELECT * FROM przebieg WHERE automat_id = ?"
        parametry: list[str] = [automat_id]
        if od is not None:
            zapytanie += " AND start >= ?"
            parametry.append(od.isoformat())
        wiersze = self.polaczenie.execute(zapytanie + " ORDER BY start", parametry)
        return [
            Przebieg(
                automat_id=w["automat_id"],
                start=datetime.fromisoformat(w["start"]),
                wynik=w["wynik"],
                koniec=datetime.fromisoformat(w["koniec"]) if w["koniec"] else None,
                kod=w["kod"],
                czas_s=w["czas_s"],
                powod=w["powod"],
                koniec_wydruku=w["koniec_wydruku"],
            )
            for w in wiersze
        ]

    def ustawienie(self, klucz: str, domyslnie: str = "") -> str:
        w = self.polaczenie.execute(
            "SELECT wartosc FROM ustawienia WHERE klucz = ?", (klucz,)
        ).fetchone()
        return w["wartosc"] if w else domyslnie

    def ostatnie_przebiegi(self, automat_id: str, ile: int) -> list[Przebieg]:
        """Najnowsze przebiegi automatu, od najnowszego."""
        return self.przebiegi(automat_id)[::-1][:ile]
