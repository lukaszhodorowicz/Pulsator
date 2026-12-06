"""Przepinanie pojedynczego wpisu crona na nakładkę `pulsator uruchom <id>` z kopią i cofnięciem."""

import shlex
from dataclasses import dataclass
from pathlib import Path

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.system import Polecenia
from pulsator.zegar import Zegar
from pulsator.zrodla.cron import rozbierz_wiersz_crona

KATALOG_KOPII = "kopie-crontaba"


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


def zamien_wiersz_na_nakladke(crontab: str, automat_id: str) -> tuple[str, str, str] | None:
    """Zamienia jeden wiersz na `pulsator uruchom <id>`; None jeśli już jest przepięty."""
    wiersze = crontab.splitlines(keepends=True)
    for i, surowy_z_koncem in enumerate(wiersze):
        surowy, koniec = _podziel_wiersz(surowy_z_koncem)
        rozbity = rozbierz_wiersz_crona(surowy)
        if rozbity is None or rozbity.id != automat_id:
            continue
        if rozbity.nakladka:
            return None
        wywolanie = f"pulsator uruchom {shlex.quote(automat_id)}"
        wiersze[i] = f"{rozbity.prefiks}{wywolanie}{rozbity.komentarz_sufiks}{koniec}"
        return "".join(wiersze), surowy, rozbity.polecenie
    raise BladSledzenia("brak_wpisu_w_crontabie", 409)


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
    baza: Baza, polecenia: Polecenia, zegar: Zegar, automat_id: str
) -> WynikSledzenia:
    """Tworzy kopię crontaba, przepina jeden wpis na nakładkę i zapisuje oryginał w bazie (S16)."""
    _automat_crona(baza, automat_id)
    stary_crontab = _odczytaj_crontab(polecenia)
    zmiana = zamien_wiersz_na_nakladke(stary_crontab, automat_id)
    if zmiana is None:
        with baza.polaczenie:
            baza.polaczenie.execute("UPDATE automat SET sledzony = 1 WHERE id = ?", (automat_id,))
        return WynikSledzenia(automat_id, True, None)
    nowy_crontab, oryginalny_wiersz, oryginalne_polecenie = zmiana
    kopia = kopia_crontaba(baza.sciezka.parent, stary_crontab, zegar)
    _zapisz_crontab(polecenia, nowy_crontab)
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
