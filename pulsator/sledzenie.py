"""Przepinanie pojedynczego wpisu crona na nakładkę `pulsator uruchom <id>` z kopią i cofnięciem."""

import logging
from dataclasses import dataclass
from pathlib import Path

from pulsator.baza import Baza
from pulsator.harmonogram.cron import PREFIKS_WSTRZYMANIA
from pulsator.model import Automat
from pulsator.sciezka_nakladki import wiersz_z_pelna_sciezka, wywolanie_nakladki
from pulsator.sterowanie.cron import DOPISEK
from pulsator.system import Polecenia
from pulsator.zegar import Zegar
from pulsator.zrodla.cron import RozbityWiersz, rozbierz_wiersz_crona

KATALOG_KOPII = "kopie-crontaba"
log = logging.getLogger(__name__)


class BladSledzenia(Exception):
    """Kontrolowany błąd włączania albo cofania śledzenia wpisu crona."""

    def __init__(self, klucz: str, kod_http: int) -> None:
        super().__init__(klucz)
        self.klucz = klucz
        self.kod_http = kod_http


@dataclass(frozen=True)
class WynikSledzenia:
    id: str
    sledzony: bool
    kopia: Path | None = None


def _podziel_wiersz(wiersz_z_koncem: str) -> tuple[str, str]:
    bez = wiersz_z_koncem.rstrip("\r\n")
    return bez, wiersz_z_koncem[len(bez) :]


def kopia_crontaba(katalog_danych: Path, tresc: str, zegar: Zegar) -> Path:
    """Zapisuje kopię crontaba w katalogu danych Pulsatora bez nadpisywania wcześniejszych."""
    katalog = katalog_danych / KATALOG_KOPII
    katalog.mkdir(parents=True, exist_ok=True)
    znacznik = zegar.teraz().strftime("%Y%m%d-%H%M%S")
    sciezka = katalog / f"crontab-{znacznik}.txt"
    nr = 1
    while sciezka.exists():
        sciezka = katalog / f"crontab-{znacznik}_{nr}.txt"
        nr += 1
    sciezka.write_text(tresc, encoding="utf-8")
    return sciezka


def _odczytaj_crontab(polecenia: Polecenia) -> str:
    w = polecenia.uruchom(["crontab", "-l"])
    if w.kod == 0:
        return w.wyjscie
    if "no crontab" in w.blad.lower():
        raise BladSledzenia("brak_wpisu_w_crontabie", 409)
    raise BladSledzenia("blad_odczytu_crontaba", 500)


def _zapisz_crontab(polecenia: Polecenia, tresc: str) -> None:
    w = polecenia.uruchom(["crontab", "-"], wejscie=tresc)
    if w.kod != 0:
        raise BladSledzenia("blad_zapisu_crontaba", 500)


def _automat_crona(baza: Baza, automat_id: str) -> Automat:
    automat = baza.automat(automat_id)
    if automat is None:
        raise BladSledzenia("nie_znaleziono_automatu", 404)
    if automat.zrodlo != "cron":
        raise BladSledzenia("sledz_tylko_cron", 400)
    return automat


def _oryginalny_wiersz(baza: Baza, automat_id: str) -> str | None:
    w = baza.polaczenie.execute(
        "SELECT oryginalny_wiersz FROM sledzenie_cron WHERE automat_id = ?", (automat_id,)
    ).fetchone()
    return str(w["oryginalny_wiersz"]) if w else None


def _wiersze_automatu(
    wiersze: list[str], automat_id: str
) -> tuple[list[int], list[tuple[int, RozbityWiersz]]]:
    """Numery wierszy z nakładką i wiersze bez nakładki, które dają id `automat_id`."""
    z_nakladka: list[int] = []
    zwykle: list[tuple[int, RozbityWiersz]] = []
    for i, surowy_z_koncem in enumerate(wiersze):
        rozbity = rozbierz_wiersz_crona(_podziel_wiersz(surowy_z_koncem)[0])
        if rozbity is None or rozbity.id != automat_id:
            continue
        if rozbity.nakladka:
            z_nakladka.append(i)
        else:
            zwykle.append((i, rozbity))
    return z_nakladka, zwykle


def czy_przepiety(crontab: str, automat_id: str) -> bool:
    """Prawda, gdy automat ma w crontabie wiersz z nakładką i żadnego wiersza bez niej."""
    z_nakladka, zwykle = _wiersze_automatu(crontab.splitlines(keepends=True), automat_id)
    return bool(z_nakladka) and not zwykle


def zamien_wiersz_na_nakladke(
    crontab: str, automat_id: str, program: str = "pulsator"
) -> tuple[str, str, str] | None:
    """Zamienia wiersz automatu na `<program> uruchom <id>`; None, gdy już jest przepięty.

    Wiersz bez nakładki obok wiersza z nakładką (np. skrypt dopisał swój wpis z powrotem)
    to dubel: znika, bo nakładka już uruchamia to polecenie o tej porze.
    `program` to pełna ścieżka do `pulsator`: cron ma w PATH tylko /usr/bin:/bin.
    """
    wiersze = crontab.splitlines(keepends=True)
    z_nakladka, zwykle = _wiersze_automatu(wiersze, automat_id)
    if not zwykle:
        if z_nakladka:
            return None
        raise BladSledzenia("brak_wpisu_w_crontabie", 409)
    pierwszy, rozbity = zwykle[0]
    surowy, koniec = _podziel_wiersz(wiersze[pierwszy])
    do_usuniecia = {i for i, _ in zwykle}
    if not z_nakladka:
        wywolanie = wywolanie_nakladki(program, automat_id)
        wiersze[pierwszy] = f"{rozbity.prefiks}{wywolanie}{rozbity.komentarz_sufiks}{koniec}"
        do_usuniecia.discard(pierwszy)
    nowy = "".join(w for i, w in enumerate(wiersze) if i not in do_usuniecia)
    return nowy, surowy, rozbity.polecenie


def przywroc_wiersz_crontaba(crontab: str, automat_id: str, oryginalny_wiersz: str) -> str:
    """Zamienia wiersz z nakładką dla `automat_id` z powrotem na oryginalny wiersz."""
    wiersze = crontab.splitlines(keepends=True)
    for i, surowy_z_koncem in enumerate(wiersze):
        surowy, koniec = _podziel_wiersz(surowy_z_koncem)
        rozbity = rozbierz_wiersz_crona(surowy)
        if rozbity is not None and rozbity.nakladka and rozbity.id == automat_id:
            wiersze[i] = f"{oryginalny_wiersz}{koniec}"
            return "".join(wiersze)
    raise BladSledzenia("brak_wpisu_w_crontabie", 409)


def wlacz_sledzenie(
    baza: Baza, polecenia: Polecenia, zegar: Zegar, automat_id: str, program: str = "pulsator"
) -> WynikSledzenia:
    """Tworzy kopię crontaba, przepina jeden wpis na nakładkę i zapisuje oryginał w bazie (S16).

    Baza dostaje sledzony = 1 dopiero, gdy crontab odczytany po zapisie ma wiersz z nakładką.
    """
    _automat_crona(baza, automat_id)
    stary_crontab = _odczytaj_crontab(polecenia)
    zmiana = zamien_wiersz_na_nakladke(stary_crontab, automat_id, program)
    if zmiana is None:
        with baza.polaczenie:
            baza.polaczenie.execute("UPDATE automat SET sledzony = 1 WHERE id = ?", (automat_id,))
        return WynikSledzenia(automat_id, True, None)
    nowy_crontab, oryginalny_wiersz, oryginalne_polecenie = zmiana
    kopia = kopia_crontaba(baza.sciezka.parent, stary_crontab, zegar)
    _zapisz_crontab(polecenia, nowy_crontab)
    if not czy_przepiety(_odczytaj_crontab(polecenia), automat_id):
        raise BladSledzenia("nie_przepieto_wpisu", 409)
    with baza.polaczenie:
        baza.polaczenie.execute(
            "INSERT OR REPLACE INTO sledzenie_cron (automat_id, oryginalny_wiersz) VALUES (?, ?)",
            (automat_id, oryginalny_wiersz),
        )
        baza.polaczenie.execute(
            "UPDATE automat SET sledzony = 1, polecenie = ? WHERE id = ?",
            (oryginalne_polecenie, automat_id),
        )
    return WynikSledzenia(automat_id, True, kopia)


def wylacz_sledzenie(
    baza: Baza, polecenia: Polecenia, zegar: Zegar, automat_id: str
) -> WynikSledzenia:
    """Cofa przepięcie wpisu crona, przywracając oryginalny wiersz w crontabie."""
    automat = _automat_crona(baza, automat_id)
    oryginal = _oryginalny_wiersz(baza, automat_id)
    if not automat.sledzony and oryginal is None:
        return WynikSledzenia(automat_id, False, None)
    if oryginal is None:
        raise BladSledzenia("brak_oryginalnego_wpisu", 409)
    stary_crontab = _odczytaj_crontab(polecenia)
    nowy_crontab = przywroc_wiersz_crontaba(stary_crontab, automat_id, oryginal)
    kopia = kopia_crontaba(baza.sciezka.parent, stary_crontab, zegar)
    _zapisz_crontab(polecenia, nowy_crontab)
    with baza.polaczenie:
        baza.polaczenie.execute("UPDATE automat SET sledzony = 0 WHERE id = ?", (automat_id,))
        baza.polaczenie.execute("DELETE FROM sledzenie_cron WHERE automat_id = ?", (automat_id,))
    return WynikSledzenia(automat_id, False, kopia)


def _napraw_wiersz(wiersz: str, program: str) -> str:
    """Pełna ścieżka w wierszu z nakładką, także wstrzymanym przez panel albo Harmonogram."""
    if wiersz.startswith(PREFIKS_WSTRZYMANIA):
        reszta = wiersz[len(PREFIKS_WSTRZYMANIA) :]
        return PREFIKS_WSTRZYMANIA + wiersz_z_pelna_sciezka(reszta, program)
    if wiersz.startswith("#") and wiersz.endswith(DOPISEK):
        srodek = wiersz[1 : -len(DOPISEK)]
        return f"#{wiersz_z_pelna_sciezka(srodek, program)}{DOPISEK}"
    return wiersz_z_pelna_sciezka(wiersz, program)


def napraw_crontab(crontab: str, program: str) -> str:
    """Crontab, w którym wiersze z samym `pulsator uruchom` mają pełną ścieżkę programu."""
    wiersze = crontab.splitlines(keepends=True)
    for i, surowy_z_koncem in enumerate(wiersze):
        surowy, koniec = _podziel_wiersz(surowy_z_koncem)
        wiersze[i] = _napraw_wiersz(surowy, program) + koniec
    return "".join(wiersze)


def napraw_sciezki_w_crontabie(
    polecenia: Polecenia, zegar: Zegar, katalog_danych: Path, program: str
) -> Path | None:
    """Naprawa instalacji sprzed pełnej ścieżki: kopia crontaba, potem zapis poprawionych wierszy.

    Zwraca ścieżkę kopii; None, gdy nie było czego zmieniać albo odczyt lub zapis zawiódł.
    """
    odczyt = polecenia.uruchom(["crontab", "-l"])
    if odczyt.kod != 0:
        return None
    nowy = napraw_crontab(odczyt.wyjscie, program)
    if nowy == odczyt.wyjscie:
        return None
    kopia = kopia_crontaba(katalog_danych, odczyt.wyjscie, zegar)
    try:
        _zapisz_crontab(polecenia, nowy)
    except BladSledzenia:
        log.warning("nie zapisano crontaba z pełną ścieżką pulsatora; kopia: %s", kopia)
        return None
    return kopia
