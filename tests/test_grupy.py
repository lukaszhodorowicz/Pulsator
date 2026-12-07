"""Testy przypisywania grup, własnych grup i chowania automatów (S11, S12, S21, S22, S23)."""

from pathlib import Path

import pytest

from pulsator.baza import Baza
from pulsator.grupy import dobierz_grupe, przypisz_grupe, wykryj_ze_zrodel, zapisz_wykryty
from pulsator.model import Automat, Rodzaj
from pulsator.napisy import napisy, slownik_grup
from pulsator.widok import stan_panelu
from pulsator.zrodla import UdawaneZrodlo
from tests.conftest import TERAZ


def automat(
    id_: str = "a1",
    nazwa: str = "Zadanie",
    polecenie: str = "/bin/true",
    skill: str | None = None,
    rodzaj: Rodzaj = "porowy",
    grupa: str = "Inne",
    grupa_uzytkownika: bool = False,
) -> Automat:
    return Automat(
        id=id_,
        maszyna="laptop",
        zrodlo="cron",
        nazwa=nazwa,
        polecenie=polecenie,
        skill=skill,
        rodzaj=rodzaj,
        grupa=grupa,
        grupa_uzytkownika=grupa_uzytkownika,
    )


def test_slownik_grup_wczytany_z_pliku_json() -> None:
    domyslna, slownik = slownik_grup()
    assert domyslna == "Inne"
    assert {"Poczta", "Forum", "Kopie", "Komentarze", "Przypomnienia"} <= slownik.keys()


@pytest.mark.parametrize(
    ("nazwa", "polecenie", "skill", "oczekiwana"),
    [
        ("Nocna migawka poczty", "/usr/bin/skrypt.sh", None, "Poczta"),
        ("Wysyłka maili", "python3 send.py", None, "Poczta"),
        ("Zadanie", "python3 /home/u/dmarc_raport.py", None, "Poczta"),
        ("Zbiorczy newsletter", "run.sh", None, "Poczta"),
        ("Poranny przegląd", "claude -p run", "inbox", "Poczta"),
        ("Poranny raport forum", "run.py", None, "Forum"),
        ("Kopia materiałów", "/bin/run.sh", None, "Kopie"),
        ("Zapis danych", "/usr/bin/restic backup /home", None, "Kopie"),
        ("Nocny zrzut", "/opt/backup-db.sh", None, "Kopie"),
        ("Przegląd", "claude -p run", "komentarze-dzienne", "Komentarze"),
        ("Przypomnienie o terminie", "notify.sh", None, "Przypomnienia"),
    ],
)
def test_S21_dobierz_grupe_po_nazwie_poleceniu_i_skillu(
    nazwa: str, polecenie: str, skill: str | None, oczekiwana: str
) -> None:
    """S21: wykryty automat trafia do grupy dobranej po nazwie, poleceniu albo skillu."""
    assert dobierz_grupe(automat(nazwa=nazwa, polecenie=polecenie, skill=skill)) == oczekiwana


@pytest.mark.parametrize(
    ("nazwa", "polecenie", "skill"),
    [
        ("Notatki", "/usr/local/bin/notatki", None),
        ("Odnowienie tokenu API", "python3 odnow_token.py", None),
        ("Zadanie X", "/bin/true", "nieznany-skill"),
    ],
)
def test_S22_automat_bez_dopasowania_trafia_do_inne(
    nazwa: str, polecenie: str, skill: str | None
) -> None:
    """S22: automat bez dopasowania słów ze słownika trafia do grupy »Inne«."""
    assert dobierz_grupe(automat(nazwa=nazwa, polecenie=polecenie, skill=skill)) == "Inne"


def test_S21_pierwsze_wykrycie_przypisuje_grupe_w_bazie(baza: Baza) -> None:
    """S21: przy pierwszym wykryciu automat dostaje grupę ze słownika."""
    zapisany = zapisz_wykryty(
        baza, automat(id_="cron:1", nazwa="Kopia projektu", polecenie="restic backup /dom")
    )
    assert zapisany.grupa == "Kopie"
    assert not zapisany.grupa_uzytkownika
    odczytany = baza.automat("cron:1")
    assert odczytany is not None and odczytany.grupa == "Kopie"


def test_S22_pierwsze_wykrycie_bez_dopasowania_daje_inne(baza: Baza) -> None:
    """S22: pierwsze wykrycie bez dopasowania zapisuje automat w grupie »Inne«."""
    zapisany = zapisz_wykryty(baza, automat(id_="cron:2", nazwa="Notatki", polecenie="/bin/notatki"))
    assert zapisany.grupa == "Inne"


def test_grupa_uzytkownika_ma_pierwszenstwo_i_nie_jest_nadpisywana(baza: Baza) -> None:
    """Grupa ustawiona przez użytkownika nie zostaje nadpisana przy kolejnym wykryciu."""
    a = automat(id_="cron:1", nazwa="Nocna kopia", polecenie="restic backup /dom")
    zapisz_wykryty(baza, a)
    assert baza.ustaw_grupe("cron:1", "Moja grupa") is not None

    ponownie = zapisz_wykryty(
        baza, automat(id_="cron:1", nazwa="Nocna kopia", polecenie="restic backup /dom --nowe")
    )
    assert ponownie.grupa == "Moja grupa"
    assert ponownie.grupa_uzytkownika
    assert ponownie.polecenie == "restic backup /dom --nowe"


def test_grupa_inne_ustawiona_przez_uzytkownika_tez_nie_jest_nadpisywana(baza: Baza) -> None:
    """Przeniesienie przez użytkownika do »Inne« nie cofa się przy kolejnym wykryciu."""
    a = automat(id_="cron:1", nazwa="Nocna poczta", polecenie="mail-sync.py")
    zapisz_wykryty(baza, a)
    assert baza.automat("cron:1") is not None
    baza.ustaw_grupe("cron:1", "Inne")

    ponownie = zapisz_wykryty(baza, a)
    assert ponownie.grupa == "Inne"
    assert ponownie.grupa_uzytkownika


def test_przypisz_grupe_szanuje_flage_uzytkownika() -> None:
    a = automat(nazwa="Poczta", polecenie="mail.py", grupa="Wlasna", grupa_uzytkownika=True)
    assert przypisz_grupe(a).grupa == "Wlasna"


@pytest.mark.parametrize(
    ("nazwa", "polecenie", "skill"),
    [
        ("Ekran zdalny", "python3 komentarz-ekran.py", None),
        ("Demon zdarzeń", "/usr/local/bin/demon-zdarzen", None),
        ("Strażnik poczty", "python3 mail-watch.py", "inbox"),
    ],
)
def test_S21_automat_ciagly_trafia_do_dzialaja_caly_czas_mimo_slownika(
    baza: Baza, nazwa: str, polecenie: str, skill: str | None
) -> None:
    """S21: automat z rodzaj=ciagly dostaje grupę »Działają cały czas« przed słownikiem słów."""
    grupa_ciagle = napisy()["grupa_ciagle"]
    assert grupa_ciagle == "Działają cały czas"
    a = automat(
        id_="systemd:u.service", nazwa=nazwa, polecenie=polecenie, skill=skill, rodzaj="ciagly"
    )
    assert dobierz_grupe(a) == grupa_ciagle
    assert przypisz_grupe(a).grupa == grupa_ciagle
    zapisany = zapisz_wykryty(baza, a)
    assert zapisany.grupa == grupa_ciagle
    assert not zapisany.grupa_uzytkownika


def test_S23_automat_ciagly_przeniesiony_recznie_zostaje_w_grupie(baza: Baza) -> None:
    """S23: automat ciągły z grupą użytkownika nie wraca do »Działają cały czas«."""
    a = automat(
        id_="systemd:ekran.service", nazwa="Ekran zdalny", polecenie="vnc", rodzaj="ciagly"
    )
    zapisz_wykryty(baza, a)
    assert baza.ustaw_grupe("systemd:ekran.service", "Komentarze") is not None

    reczny = automat(
        id_="systemd:ekran.service",
        nazwa="Ekran zdalny",
        polecenie="vnc",
        rodzaj="ciagly",
        grupa="Komentarze",
        grupa_uzytkownika=True,
    )
    assert przypisz_grupe(reczny).grupa == "Komentarze"

    ponownie = zapisz_wykryty(baza, a)
    assert ponownie.grupa == "Komentarze"
    assert ponownie.grupa_uzytkownika


def test_wykryj_ze_zrodel_pomija_niedostepne_i_zachowuje_schowanie(baza: Baza) -> None:
    """S11, S21: ponowne wykrycie ze źródeł nie odkrywa schowanego automatu."""
    a1 = automat(id_="cron:1", nazwa="Kopia", polecenie="restic backup /home")
    a2 = automat(id_="cron:2", nazwa="Notatki", polecenie="/bin/notatki")
    niedostepne = UdawaneZrodlo([automat(id_="win:1", nazwa="Poczta")], czy_dostepne=False)
    dostepne = UdawaneZrodlo([a1, a2])

    wykryj_ze_zrodel(baza, [niedostepne, dostepne])
    assert {a.id: a.grupa for a in baza.automaty()} == {"cron:1": "Kopie", "cron:2": "Inne"}

    baza.ustaw_schowany("cron:1", True)
    wykryj_ze_zrodel(baza, [dostepne])
    odczytany = baza.automat("cron:1")
    assert odczytany is not None and odczytany.schowany


def test_S11_S12_schowane_w_osobnym_polu_stanu_panelu(baza: Baza) -> None:
    """S11, S12: schowany automat znika z »automaty« i pojawia się w »schowane«."""
    baza.zapisz_automat(automat(id_="a1", nazwa="Widoczny", grupa="Poczta"))
    baza.zapisz_automat(automat(id_="a2", nazwa="Ukryty", grupa="Kopie"))
    baza.ustaw_schowany("a2", True)

    stan = stan_panelu(baza, TERAZ)
    assert [a["id"] for a in stan["automaty"]] == ["a1"]
    assert [s["id"] for s in stan["schowane"]] == ["a2"]
    assert stan["schowane"][0]["nazwa"] == "Ukryty"
    assert stan["schowane"][0]["grupa"] == "Kopie"

    baza.ustaw_schowany("a2", False)
    stan_po = stan_panelu(baza, TERAZ)
    assert {a["id"] for a in stan_po["automaty"]} == {"a1", "a2"}
    assert stan_po["schowane"] == []


def test_S23_zmiana_grupy_i_wlasna_grupa_zostaja_po_ponownym_otwarciu_bazy(tmp_path: Path) -> None:
    """S23: przeniesienie do nowej grupy zostaje zapisane trwale w bazie."""
    sciezka = tmp_path / "pulsator.sqlite"
    b1 = Baza(sciezka)
    zapisz_wykryty(b1, automat(id_="a1", nazwa="Kopia", polecenie="restic backup"))
    b1.ustaw_grupe("a1", "Domowe")
    b1.zamknij()

    b2 = Baza(sciezka)
    stan = stan_panelu(b2, TERAZ)
    assert stan["automaty"][0]["grupa"] == "Domowe"
    assert "Domowe" in stan["grupy"]
    b2.zamknij()


def test_kolejnosc_grup_znane_wlasne_i_inne(baza: Baza) -> None:
    baza.zapisz_automat(automat(id_="a1", grupa="Inne"))
    baza.zapisz_automat(automat(id_="a2", grupa="Kopie"))
    baza.zapisz_automat(automat(id_="a3", grupa="Poczta"))
    baza.ustaw_grupe("a1", "Projekt X")
    baza.zapisz_automat(automat(id_="a4", grupa="Inne"))
    assert stan_panelu(baza, TERAZ)["grupy"] == ["Poczta", "Kopie", "Projekt X", "Inne"]


def test_stara_baza_bez_kolumny_grupa_uzytkownika_dostaje_kolumne(tmp_path: Path) -> None:
    import sqlite3

    sciezka = tmp_path / "stara.sqlite"
    pol = sqlite3.connect(sciezka)
    pol.execute(
        "CREATE TABLE automat ("
        "id TEXT PRIMARY KEY, maszyna TEXT NOT NULL, zrodlo TEXT NOT NULL, nazwa TEXT NOT NULL, "
        "polecenie TEXT NOT NULL, harmonogram_slowami TEXT NOT NULL DEFAULT '', "
        "rodzaj TEXT NOT NULL DEFAULT 'porowy', grupa TEXT NOT NULL DEFAULT 'Inne', "
        "schowany INTEGER NOT NULL DEFAULT 0, wstrzymany INTEGER NOT NULL DEFAULT 0, "
        "sledzony INTEGER NOT NULL DEFAULT 0, poziom_zgody TEXT NOT NULL DEFAULT 'auto', "
        "skill TEXT, co_ma_zrobic TEXT)"
    )
    pol.execute(
        "INSERT INTO automat (id, maszyna, zrodlo, nazwa, polecenie, grupa) "
        "VALUES ('a1', 'm', 'cron', 'Kopia', 'x', 'Kopie')"
    )
    pol.commit()
    pol.close()

    b = Baza(sciezka)
    a = b.automat("a1")
    assert a is not None and a.grupa == "Kopie" and not a.grupa_uzytkownika
    b.zamknij()
