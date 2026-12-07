"""Testy bazy SQLite: schemat zakładany przy starcie i migracja istniejącej bazy."""

import sqlite3
from datetime import timedelta
from pathlib import Path

from pulsator import baza as modul_bazy
from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from tests.conftest import TERAZ


def test_baza_zaklada_tabele(baza: Baza) -> None:
    assert {"maszyna", "komputer", "automat", "przebieg", "grupa", "ustawienia"} <= baza.tabele()


def test_tabela_komputer_ma_wymagane_kolumny_i_zapisuje_migawke(baza: Baza) -> None:
    kolumny = {w["name"]: w["pk"] for w in baza.polaczenie.execute("PRAGMA table_info(komputer)")}
    assert set(kolumny) == {
        "nazwa",
        "adres_ssh",
        "system",
        "wersja",
        "commit",
        "ostatni_odczyt",
        "ostatni_blad",
        "migawka_stanu",
        "dodany",
    }
    assert kolumny["nazwa"] == 1
    with baza.polaczenie:
        baza.polaczenie.execute(
            'INSERT INTO komputer (nazwa, adres_ssh, system, wersja, "commit",'
            " ostatni_odczyt, ostatni_blad, migawka_stanu, dodany)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "vps",
                "root@vps",
                "Linux",
                "0.1.0",
                "936404c",
                TERAZ.isoformat(),
                None,
                '{"automaty": []}',
                TERAZ.isoformat(),
            ),
        )
    w = baza.polaczenie.execute("SELECT * FROM komputer WHERE nazwa = 'vps'").fetchone()
    assert w["adres_ssh"] == "root@vps"
    assert w["commit"] == "936404c"
    assert w["migawka_stanu"] == '{"automaty": []}'


def test_ponowne_otwarcie_nie_psuje_schematu(tmp_path: Path) -> None:
    sciezka = tmp_path / "b.sqlite"
    Baza(sciezka).zamknij()
    druga = Baza(sciezka)
    assert "automat" in druga.tabele()
    druga.zamknij()


def test_zapis_i_odczyt_automatu_z_przebiegiem(baza: Baza) -> None:
    automat = Automat(id="a1", maszyna="m", zrodlo="cron", nazwa="Kopia", polecenie="x")
    baza.zapisz_automat(automat)
    baza.dodaj_przebieg(Przebieg(automat_id="a1", start=TERAZ, wynik="udany", kod=0))
    assert baza.automaty() == [automat]
    assert baza.przebiegi("a1")[0].wynik == "udany"


def test_domyslny_plik_w_katalogu_danych(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert modul_bazy.domyslna_sciezka() == tmp_path / "pulsator" / "pulsator.sqlite"


def test_stara_baza_dostaje_kolumne_opisu(tmp_path: Path) -> None:
    """Baza sprzed pola »opis« dostaje kolumnę przy otwarciu, a automaty mają pusty opis."""
    sciezka = tmp_path / "b.sqlite"
    pierwsza = Baza(sciezka)
    automat = Automat(id="a", maszyna="m", zrodlo="cron", nazwa="K", polecenie="x")
    pierwsza.zapisz_automat(automat)
    pierwsza.polaczenie.execute("ALTER TABLE automat DROP COLUMN opis")
    pierwsza.polaczenie.commit()
    pierwsza.zamknij()
    druga = Baza(sciezka)
    assert druga.automat("a") == automat
    druga.zamknij()


def test_stara_baza_bez_kolumny_pochodzenie_migruje_i_nie_blokuje_nakladki(tmp_path: Path) -> None:
    """Istniejąca baza bez kolumny pochodzenie dostaje ją z domyślnym »zrodlo«."""
    sciezka = tmp_path / "stara.sqlite"
    pol = sqlite3.connect(sciezka)
    pol.execute(
        "CREATE TABLE automat ("
        "id TEXT PRIMARY KEY, maszyna TEXT NOT NULL, zrodlo TEXT NOT NULL, nazwa TEXT NOT NULL, "
        "polecenie TEXT NOT NULL, harmonogram_slowami TEXT NOT NULL DEFAULT '', "
        "rodzaj TEXT NOT NULL DEFAULT 'porowy', grupa TEXT NOT NULL DEFAULT 'Inne', "
        "grupa_uzytkownika INTEGER NOT NULL DEFAULT 0, "
        "schowany INTEGER NOT NULL DEFAULT 0, wstrzymany INTEGER NOT NULL DEFAULT 0, "
        "sledzony INTEGER NOT NULL DEFAULT 0, poziom_zgody TEXT NOT NULL DEFAULT 'auto', "
        "skill TEXT, co_ma_zrobic TEXT)"
    )
    pol.execute(
        "CREATE TABLE przebieg ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, automat_id TEXT NOT NULL, "
        "start TEXT NOT NULL, wynik TEXT NOT NULL, koniec TEXT, kod INTEGER, czas_s REAL, "
        "powod TEXT, koniec_wydruku TEXT)"
    )
    pol.execute(
        "INSERT INTO automat (id, maszyna, zrodlo, nazwa, polecenie) "
        "VALUES ('a1', 'm', 'cron', 'Kopia', 'x')"
    )
    pol.execute(
        "INSERT INTO przebieg (automat_id, start, wynik) VALUES ('a1', ?, 'ruszyl')",
        ((TERAZ - timedelta(minutes=2)).isoformat(),),
    )
    pol.commit()
    pol.close()

    b = Baza(sciezka)
    try:
        stare = b.przebiegi("a1")
        assert len(stare) == 1
        assert stare[0].pochodzenie == "zrodlo"

        numer = b.zacznij_przebieg(Przebieg("a1", TERAZ, "ruszyl"), TERAZ - timedelta(hours=1))
        assert numer is not None
        assert b.przebiegi("a1")[-1].pochodzenie == "nakladka"

        drugi = b.zacznij_przebieg(
            Przebieg("a1", TERAZ + timedelta(minutes=2), "ruszyl"),
            TERAZ + timedelta(minutes=2) - timedelta(hours=1),
        )
        assert drugi is None
    finally:
        b.zamknij()


def test_migracja_zmienia_stary_wpis_pominiety_na_wynik_pominiety(tmp_path: Path) -> None:
    """Istniejące przebiegi z wynikiem »blad« i powodem pominięcia dostają wynik »pominiety«."""
    sciezka = tmp_path / "migracja.sqlite"
    b = Baza(sciezka)
    b.zapisz_automat(Automat(id="a1", maszyna="m", zrodlo="cron", nazwa="Indeks", polecenie="x"))
    t1 = (TERAZ - timedelta(minutes=30)).isoformat()
    t2 = (TERAZ - timedelta(minutes=20)).isoformat()
    t3 = (TERAZ - timedelta(minutes=10)).isoformat()
    with b.polaczenie:
        b.polaczenie.execute(
            "INSERT INTO przebieg"
            " (automat_id, start, wynik, koniec, czas_s, powod, pochodzenie)"
            " VALUES ('a1', ?, 'blad', ?, 0.0, 'pominięty, poprzedni trwa', 'nakladka')",
            (t1, t1),
        )
        b.polaczenie.execute(
            "INSERT INTO przebieg"
            " (automat_id, start, wynik, koniec, kod, czas_s, powod, pochodzenie)"
            " VALUES ('a1', ?, 'blad', ?, 1, 5.0, 'kod wyjścia 1', 'nakladka')",
            (t2, t2),
        )
        b.polaczenie.execute(
            "INSERT INTO przebieg"
            " (automat_id, start, wynik, koniec, kod, czas_s, pochodzenie)"
            " VALUES ('a1', ?, 'udany', ?, 0, 12.0, 'nakladka')",
            (t3, t3),
        )
    b.zamknij()

    po = Baza(sciezka)
    try:
        wyniki = [(p.wynik, p.powod) for p in po.przebiegi("a1")]
        assert wyniki == [
            ("pominiety", "pominięty, poprzedni trwa"),
            ("blad", "kod wyjścia 1"),
            ("udany", None),
        ]
    finally:
        po.zamknij()
