"""Automatyczne przypisywanie grup ze słownika słów i rejestrowanie wykrytych automatów."""

from collections.abc import Iterable
from dataclasses import replace

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy, slownik_grup
from pulsator.zrodla import ZrodloAutomatow
from pulsator.zrodla.cron import czy_sama_nakladka


def dobierz_grupe(
    automat: Automat,
    slownik: dict[str, list[str]] | None = None,
    domyslna: str | None = None,
) -> str:
    """Dobiera grupę: ciągłym »Działają cały czas«, pozostałym ze słownika z grupy-pl.json."""
    if automat.rodzaj == "ciagly":
        return napisy()["grupa_ciagle"]
    dom_z_pliku, slownik_z_pliku = slownik_grup()
    mapa = slownik_z_pliku if slownik is None else slownik
    domyslna_nazwa = dom_z_pliku if domyslna is None else domyslna
    pola = [p.casefold() for p in (automat.nazwa, automat.skill, automat.polecenie) if p]
    for pole in pola:
        for nazwa_grupy, slowa in mapa.items():
            if any(slowo.casefold() in pole for slowo in slowa):
                return nazwa_grupy
    return domyslna_nazwa


def przypisz_grupe(
    automat: Automat,
    slownik: dict[str, list[str]] | None = None,
    domyslna: str | None = None,
) -> Automat:
    """Zwraca automat z dobraną grupą; grupa ustawiona przez użytkownika ma pierwszeństwo."""
    if automat.grupa_uzytkownika:
        return automat
    return replace(automat, grupa=dobierz_grupe(automat, slownik=slownik, domyslna=domyslna))


def zapisz_wykryty(baza: Baza, automat: Automat) -> Automat:
    """Zapisuje wykryty automat: dobiera grupę przy pierwszym wykryciu, dalej zachowuje wybór."""
    istniejacy = baza.automat(automat.id)
    if istniejacy is None:
        do_zapisu = przypisz_grupe(automat)
    else:
        poziom = automat.poziom_zgody if automat.poziom_zgody != "auto" else istniejacy.poziom_zgody
        co_ma = (
            automat.co_ma_zrobic if automat.co_ma_zrobic is not None else istniejacy.co_ma_zrobic
        )
        nakladka = automat.sledzony and czy_sama_nakladka(automat.polecenie)
        polecenie = (
            istniejacy.polecenie
            if nakladka and not czy_sama_nakladka(istniejacy.polecenie)
            else automat.polecenie
        )
        nazwa = (
            istniejacy.nazwa
            if nakladka and istniejacy.nazwa and automat.nazwa == automat.id
            else automat.nazwa
        )
        grupa = (
            dobierz_grupe(automat)
            if not istniejacy.grupa_uzytkownika and automat.rodzaj == "ciagly"
            else istniejacy.grupa
        )
        do_zapisu = replace(
            automat,
            nazwa=nazwa,
            polecenie=polecenie,
            grupa=grupa,
            grupa_uzytkownika=istniejacy.grupa_uzytkownika,
            schowany=istniejacy.schowany,
            wstrzymany=istniejacy.wstrzymany,
            poziom_zgody=poziom,
            co_ma_zrobic=co_ma,
        )
    baza.zapisz_automat(do_zapisu)
    return do_zapisu


def wykryj_ze_zrodel(baza: Baza, zrodla: Iterable[ZrodloAutomatow]) -> list[Automat]:
    """Odczytuje automaty z dostępnych źródeł i zapisuje je z zachowaniem grup i ukryć."""
    wynik: list[Automat] = []
    for zrodlo in zrodla:
        if zrodlo.dostepne():
            for a in zrodlo.automaty():
                wynik.append(zapisz_wykryty(baza, a))
    return wynik


def uporzadkuj_grupy(nazwy: Iterable[str]) -> list[str]:
    """Układa nazwy grup: najpierw znane ze słownika, potem własne, na końcu domyślna »Inne«."""
    domyslna, slownik = slownik_grup()
    unikalne = list(dict.fromkeys(nazwy))
    zbior = set(unikalne)
    znane = [g for g in slownik if g in zbior]
    wlasne = [g for g in unikalne if g not in slownik and g != domyslna]
    koniec = [domyslna] if domyslna in zbior else []
    return znane + wlasne + koniec
