"""Baza SQLite Pulsatora w katalogu danych użytkownika; schemat zakładany przy starcie."""

import os
import sqlite3
from dataclasses import astuple, fields, replace
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from pulsator.model import Automat, Przebieg, StanUslugi
from pulsator.napisy import napisy
from pulsator.schemat import NOWA_GRUPA, SCHEMAT, WSTAW, ZAKONCZ, ZNANE_STARTY

POLA_AUTOMATU = [p.name for p in fields(Automat)]
DOPISANE_KOLUMNY = (
    ("automat", "grupa_uzytkownika", "INTEGER NOT NULL DEFAULT 0"),
    ("automat", "opis", "TEXT NOT NULL DEFAULT ''"),
    ("przebieg", "pochodzenie", "TEXT NOT NULL DEFAULT 'zrodlo'"),
)
LOGICZNE = {"schowany", "wstrzymany", "sledzony", "grupa_uzytkownika"}


@lru_cache(maxsize=1 << 16)
def _iso(chwila: datetime) -> str:
    """Chwila w UTC, żeby porównania tekstów w SQLite szły zgodnie z czasem."""
    return chwila.astimezone(UTC).isoformat() if chwila.tzinfo else chwila.isoformat()


def _wartosci_przebiegu(p: Przebieg) -> tuple[Any, ...]:
    koniec = _iso(p.koniec) if p.koniec else None
    return (p.wynik, koniec, p.kod, p.czas_s, p.powod, p.koniec_wydruku)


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
        # Pierwszy obieg dopisuje setki tysięcy startów w jednej transakcji: większa pamięć stron.
        self.polaczenie.execute("PRAGMA cache_size = -65536")
        self.polaczenie.executescript(SCHEMAT)
        self._uzupelnij_kolumny()
        self._migruj_pominiete()

    def _uzupelnij_kolumny(self) -> None:
        for tabela, kolumna, definicja in DOPISANE_KOLUMNY:
            istniejace = {
                w["name"] for w in self.polaczenie.execute(f"PRAGMA table_info({tabela})")
            }
            if kolumna not in istniejace:
                with self.polaczenie:
                    self.polaczenie.execute(
                        f"ALTER TABLE {tabela} ADD COLUMN {kolumna} {definicja}"
                    )

    def _migruj_pominiete(self) -> None:
        powod = napisy()["powod_pominiety"]
        if self.polaczenie.execute(
            "SELECT 1 FROM przebieg WHERE wynik = 'blad' AND powod = ? LIMIT 1", (powod,)
        ).fetchone():
            with self.polaczenie:
                self.polaczenie.execute(
                    "UPDATE przebieg SET wynik = 'pominiety' WHERE wynik = 'blad' AND powod = ?",
                    (powod,),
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
            self.polaczenie.execute(NOWA_GRUPA, (nazwa,))

    def grupy(self) -> list[str]:
        wiersze = self.polaczenie.execute("SELECT nazwa FROM grupa ORDER BY kolejnosc, nazwa")
        return [str(w["nazwa"]) for w in wiersze]

    def ustaw_grupe(self, automat_id: str, grupa: str) -> Automat | None:
        if self.automat(automat_id) is None:
            return None
        with self.polaczenie:
            self.polaczenie.execute(NOWA_GRUPA, (grupa,))
            self.polaczenie.execute(
                "UPDATE automat SET grupa = ?, grupa_uzytkownika = 1 WHERE id = ?",
                (grupa, automat_id),
            )
        return self.automat(automat_id)

    def ustaw_schowany(self, automat_id: str, schowany: bool) -> Automat | None:
        return self._ustaw_logiczne(automat_id, "schowany", schowany)

    def ustaw_wstrzymany(self, automat_id: str, wstrzymany: bool) -> Automat | None:
        return self._ustaw_logiczne(automat_id, "wstrzymany", wstrzymany)

    def _ustaw_logiczne(self, automat_id: str, pole: str, wartosc: bool) -> Automat | None:
        if pole not in LOGICZNE or self.automat(automat_id) is None:
            return None
        with self.polaczenie:
            self.polaczenie.execute(
                f"UPDATE automat SET {pole} = ? WHERE id = ?", (int(wartosc), automat_id)
            )
        return self.automat(automat_id)

    @staticmethod
    def _pola_automatu(w: sqlite3.Row) -> dict[str, Any]:
        return {k: bool(w[k]) if k in LOGICZNE else w[k] for k in POLA_AUTOMATU}

    def dodaj_przebieg(self, przebieg: Przebieg) -> int:
        with self.polaczenie:
            return self._wstaw_przebieg(przebieg)

    def _wstaw_przebieg(self, przebieg: Przebieg) -> int:
        wartosci = (
            przebieg.automat_id,
            _iso(przebieg.start),
            *_wartosci_przebiegu(przebieg),
            przebieg.pochodzenie,
        )
        kursor = self.polaczenie.execute(WSTAW, wartosci)
        return int(kursor.lastrowid or 0)

    def zacznij_przebieg(self, przebieg: Przebieg, trwa_od: datetime) -> int | None:
        """Zapisuje start nakładki, chyba że jej przebieg rozpoczęty od `trwa_od` jeszcze trwa.

        Sprawdzenie i zapis idą w jednej blokującej transakcji, więc dwa równoczesne starty
        nie przejdą oba. Starty odczytane z dziennika (pochodzenie != 'nakladka') nie blokują.
        Zwraca numer zapisanego przebiegu albo None, gdy poprzedni przebieg nakładki trwa.
        """
        c = self.polaczenie
        c.execute("BEGIN IMMEDIATE")
        try:
            trwa = c.execute(
                "SELECT 1 FROM przebieg WHERE automat_id = ? AND pochodzenie = 'nakladka'"
                " AND wynik = 'ruszyl' AND koniec IS NULL AND start >= ?",
                (przebieg.automat_id, _iso(trwa_od)),
            ).fetchone()
            numer = (
                None if trwa else self._wstaw_przebieg(replace(przebieg, pochodzenie="nakladka"))
            )
            c.commit()
        except BaseException:
            c.rollback()
            raise
        return numer

    def zakoncz_przebieg(self, numer: int, przebieg: Przebieg) -> None:
        """Uzupełnia zapisany przebieg o wynik, koniec, kod, czas, powód i koniec wydruku."""
        with self.polaczenie:
            self.polaczenie.execute(ZAKONCZ, (*_wartosci_przebiegu(przebieg), numer))

    def zapisz_przebieg(self, przebieg: Przebieg) -> bool:
        """Dopisuje przebieg albo poprawia ten z tym samym startem; True = nowy przebieg."""
        return self.dopisz_przebiegi([przebieg]) == 1

    def dopisz_przebiegi(self, przebiegi: list[Przebieg]) -> int:
        """Jak `zapisz_przebieg` dla wielu naraz, w jednej transakcji; zwraca liczbę nowych."""
        c, nowe = self.polaczenie, dict[tuple[str, str], Przebieg]()
        with c:
            for a_id in dict.fromkeys(p.automat_id for p in przebiegi):
                od = _iso(min(p.start for p in przebiegi if p.automat_id == a_id))
                wiersze = c.execute(ZNANE_STARTY, (a_id, od))
                znane = {w["start"]: (w["id"], tuple(w)[2:]) for w in wiersze}
                for p in (p for p in przebiegi if p.automat_id == a_id):
                    w = znane.get(klucz := _iso(p.start))
                    if w is None:
                        nowe.setdefault((a_id, klucz), p)
                    elif w[1] != _wartosci_przebiegu(p):
                        c.execute(ZAKONCZ, (*_wartosci_przebiegu(p), w[0]))
            c.executemany(
                WSTAW, [(*k, *_wartosci_przebiegu(p), p.pochodzenie) for k, p in nowe.items()]
            )
        return len(nowe)

    def ostatni_start(self, automat_id: str) -> datetime | None:
        w = self.polaczenie.execute(
            "SELECT MAX(start) AS s FROM przebieg WHERE automat_id = ?", (automat_id,)
        ).fetchone()
        return datetime.fromisoformat(w["s"]) if w["s"] else None

    def usun_automat(self, automat_id: str) -> None:
        """Usuwa automat, który zniknął ze źródła, razem z jego przebiegami i terminami."""
        with self.polaczenie:
            for tabela, pole in (
                ("przebieg", "automat_id"),
                ("termin", "automat_id"),
                ("stan_uslugi", "automat_id"),
                ("sledzenie_cron", "automat_id"),
                ("automat", "id"),
            ):
                self.polaczenie.execute(f"DELETE FROM {tabela} WHERE {pole} = ?", (automat_id,))

    def zapisz_terminy(self, automat_id: str, terminy: list[datetime], teraz: datetime) -> None:
        """Przyszłe terminy zastępuje nowymi; minione zostają do sprawdzania spóźnień."""
        with self.polaczenie:
            self.polaczenie.execute(
                "DELETE FROM termin WHERE automat_id = ? AND chwila >= ?", (automat_id, _iso(teraz))
            )
            self.polaczenie.executemany(
                "INSERT OR IGNORE INTO termin (automat_id, chwila) VALUES (?, ?)",
                [(automat_id, _iso(t)) for t in terminy],
            )

    def terminy(self, automat_id: str, od: datetime, do: datetime) -> list[datetime]:
        wiersze = self.polaczenie.execute(
            "SELECT chwila FROM termin WHERE automat_id = ? AND chwila >= ? AND chwila < ?"
            " ORDER BY chwila",
            (automat_id, _iso(od), _iso(do)),
        )
        return [datetime.fromisoformat(w["chwila"]) for w in wiersze]

    def nastepny_termin(self, automat_id: str, od: datetime) -> datetime | None:
        """Najbliższy zapisany termin od chwili `od` (włącznie), bez górnej granicy."""
        w = self.polaczenie.execute(
            "SELECT chwila FROM termin WHERE automat_id = ? AND chwila >= ?"
            " ORDER BY chwila LIMIT 1",
            (automat_id, _iso(od)),
        ).fetchone()
        return datetime.fromisoformat(w["chwila"]) if w else None

    def zapisz_stan_uslugi(self, automat_id: str, stan: StanUslugi | None) -> None:
        with self.polaczenie:
            self.polaczenie.execute("DELETE FROM stan_uslugi WHERE automat_id = ?", (automat_id,))
            if stan is not None:
                self.polaczenie.execute(
                    "INSERT INTO stan_uslugi (automat_id, stan, od, restarty) VALUES (?, ?, ?, ?)",
                    (automat_id, stan.stan, _iso(stan.od) if stan.od else None, stan.restarty),
                )

    def stan_uslugi(self, automat_id: str) -> StanUslugi | None:
        w = self.polaczenie.execute(
            "SELECT * FROM stan_uslugi WHERE automat_id = ?", (automat_id,)
        ).fetchone()
        if w is None:
            return None
        od = datetime.fromisoformat(w["od"]) if w["od"] else None
        return StanUslugi(stan=w["stan"], od=od, restarty=w["restarty"])

    def usun_starsze(self, granica: datetime) -> int:
        """Czyści przebiegi i terminy sprzed granicy; zwraca liczbę usuniętych przebiegów."""
        with self.polaczenie:
            k = self.polaczenie.execute("DELETE FROM przebieg WHERE start < ?", (_iso(granica),))
            self.polaczenie.execute("DELETE FROM termin WHERE chwila < ?", (_iso(granica),))
        return k.rowcount

    def przebiegi(self, automat_id: str, od: datetime | None = None) -> list[Przebieg]:
        zapytanie = "SELECT * FROM przebieg WHERE automat_id = ?"
        parametry: list[str] = [automat_id]
        if od is not None:
            zapytanie += " AND start >= ?"
            parametry.append(_iso(od))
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
                pochodzenie=w["pochodzenie"],
            )
            for w in wiersze
        ]

    def ustawienie(self, klucz: str, domyslnie: str = "") -> str:
        w = self.polaczenie.execute(
            "SELECT wartosc FROM ustawienia WHERE klucz = ?", (klucz,)
        ).fetchone()
        return w["wartosc"] if w else domyslnie

    def ustaw(self, klucz: str, wartosc: str) -> None:
        with self.polaczenie:
            self.polaczenie.execute("REPLACE INTO ustawienia VALUES (?, ?)", (klucz, wartosc))

    def ostatnie_przebiegi(self, automat_id: str, ile: int) -> list[Przebieg]:
        """Najnowsze przebiegi automatu, od najnowszego."""
        return self.przebiegi(automat_id)[::-1][:ile]
