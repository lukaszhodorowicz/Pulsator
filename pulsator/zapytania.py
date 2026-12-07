"""Szybkie zapytania SQL dla stanu panelu i szczegółów automatu (kubełki, serie, statystyki)."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from pulsator.baza import Baza
from pulsator.model import StanUslugi
from pulsator.schemat import iso_utc as _iso


def _pytajniki(automaty_id: Sequence[str]) -> str:
    return ", ".join("?" for _ in automaty_id)


def liczby_tygodnia(
    baza: Baza, od: datetime, automaty_id: Sequence[str]
) -> dict[str, tuple[int, int, int, float | None]]:
    """Liczby przebiegów z okna od `od`: (razem, udane, bledy, sredni_s) per automat."""
    if not automaty_id:
        return {}
    sql = (
        "SELECT automat_id,"
        " COUNT(*) AS razem,"
        " SUM(CASE WHEN wynik = 'udany' THEN 1 ELSE 0 END) AS ok,"
        " SUM(CASE WHEN wynik IN ('blad', 'zablokowany') THEN 1 ELSE 0 END) AS bledy,"
        " AVG(CASE WHEN czas_s IS NOT NULL AND wynik != 'pominiety' THEN czas_s END) AS sredni_s"
        f" FROM przebieg WHERE automat_id IN ({_pytajniki(automaty_id)}) AND start >= ?"
        " GROUP BY automat_id"
    )
    wynik: dict[str, tuple[int, int, int, float | None]] = {}
    for w in baza.polaczenie.execute(sql, (*automaty_id, _iso(od))):
        sredni = float(w["sredni_s"]) if w["sredni_s"] is not None else None
        wynik[str(w["automat_id"])] = (int(w["razem"]), int(w["ok"]), int(w["bledy"]), sredni)
    return wynik


def bledy_tygodnia(baza: Baza, od: datetime, automaty_id: Sequence[str]) -> dict[str, list[str]]:
    """Lista chwil startu przebiegów z błędem lub blokadą od `od`, rosnąco per automat."""
    if not automaty_id:
        return {}
    wiersze = baza.polaczenie.execute(
        "SELECT automat_id, start FROM przebieg"
        f" WHERE automat_id IN ({_pytajniki(automaty_id)})"
        " AND start >= ? AND wynik IN ('blad', 'zablokowany')"
        " ORDER BY start ASC, id ASC",
        (*automaty_id, _iso(od)),
    )
    wynik: dict[str, list[str]] = {}
    for w in wiersze:
        wynik.setdefault(str(w["automat_id"]), []).append(str(w["start"]))
    return wynik


def kubelki_osi_doby(
    baza: Baza, teraz: datetime, wstecz: int, kubel_min: int, automaty_id: Sequence[str]
) -> dict[str, list[list[int]]]:
    """Kubełki osi doby liczone w SQL: po `wstecz` kubełków [udane, bledy, ruszyl, pominiete]."""
    if not automaty_id:
        return {}
    poczatek = teraz - timedelta(minutes=wstecz * kubel_min)
    poczatek_iso = _iso(poczatek)
    teraz_iso = _iso(teraz)
    kubel_s = float(kubel_min * 60)
    wiersze = baza.polaczenie.execute(
        "SELECT automat_id,"
        " CAST((unixepoch(start, 'subsec') - unixepoch(?, 'subsec')) / ? AS INTEGER) AS kubel,"
        " SUM(CASE WHEN wynik = 'udany' THEN 1 ELSE 0 END) AS ok,"
        " SUM(CASE WHEN wynik IN ('blad', 'zablokowany') THEN 1 ELSE 0 END) AS bl,"
        " SUM(CASE WHEN wynik NOT IN ('udany', 'blad', 'zablokowany', 'pominiety')"
        " THEN 1 ELSE 0 END) AS ru,"
        " SUM(CASE WHEN wynik = 'pominiety' THEN 1 ELSE 0 END) AS pm"
        f" FROM przebieg WHERE automat_id IN ({_pytajniki(automaty_id)})"
        " AND start >= ? AND start < ?"
        " GROUP BY automat_id, kubel",
        (poczatek_iso, kubel_s, *automaty_id, poczatek_iso, teraz_iso),
    )
    wynik: dict[str, list[list[int]]] = {}
    for w in wiersze:
        i = int(w["kubel"])
        if not 0 <= i < wstecz:
            continue
        aid = str(w["automat_id"])
        os = wynik.get(aid)
        if os is None:
            os = [[0, 0, 0, 0] for _ in range(wstecz)]
            wynik[aid] = os
        os[i] = [int(w["ok"]), int(w["bl"]), int(w["ru"]), int(w["pm"])]
    return wynik


def kubelki_przyszle(
    baza: Baza, teraz: datetime, naprzod: int, kubel_min: int, automaty_id: Sequence[str]
) -> dict[str, list[int]]:
    """Kubełki zaplanowanych terminów na najbliższe godziny liczone w SQL."""
    if not automaty_id:
        return {}
    teraz_iso = _iso(teraz)
    koniec_iso = _iso(teraz + timedelta(minutes=naprzod * kubel_min))
    kubel_s = float(kubel_min * 60)
    wiersze = baza.polaczenie.execute(
        "SELECT automat_id,"
        " CAST((unixepoch(chwila, 'subsec') - unixepoch(?, 'subsec')) / ? AS INTEGER) AS kubel,"
        " COUNT(*) AS ile"
        f" FROM termin WHERE automat_id IN ({_pytajniki(automaty_id)})"
        " AND chwila >= ? AND chwila < ?"
        " GROUP BY automat_id, kubel",
        (teraz_iso, kubel_s, *automaty_id, teraz_iso, koniec_iso),
    )
    wynik: dict[str, list[int]] = {}
    for w in wiersze:
        i = int(w["kubel"])
        if not 0 <= i < naprzod:
            continue
        aid = str(w["automat_id"])
        lista = wynik.get(aid)
        if lista is None:
            lista = [0] * naprzod
            wynik[aid] = lista
        lista[i] = int(w["ile"])
    return wynik


def nastepne_terminy(baza: Baza, od: datetime, automaty_id: Sequence[str]) -> dict[str, str]:
    """Najbliższy zapisany termin od chwili `od` (włącznie) dla każdego automatu."""
    if not automaty_id:
        return {}
    wiersze = baza.polaczenie.execute(
        f"SELECT automat_id, MIN(chwila) AS nastepny FROM termin"
        f" WHERE automat_id IN ({_pytajniki(automaty_id)}) AND chwila >= ?"
        " GROUP BY automat_id",
        (*automaty_id, _iso(od)),
    )
    return {str(w["automat_id"]): str(w["nastepny"]) for w in wiersze}


def ostatnia_pora_przed(baza: Baza, automat_id: str, od: datetime, do: datetime) -> str | None:
    """Najnowsza zapisana pora z [od, do) dla automatu; służy do sprawdzania spóźnienia."""
    w = baza.polaczenie.execute(
        "SELECT MAX(chwila) AS p FROM termin WHERE automat_id = ? AND chwila >= ? AND chwila < ?",
        (automat_id, _iso(od), _iso(do)),
    ).fetchone()
    return str(w["p"]) if w and w["p"] else None


def ostatnie_seria(baza: Baza, automat_id: str, od: datetime, limit: int) -> list[dict[str, Any]]:
    """Do `limit` najnowszych przebiegów z okna od `od`, posortowane od najstarszego."""
    wiersze = baza.polaczenie.execute(
        "SELECT start, wynik, czas_s FROM przebieg"
        " WHERE automat_id = ? AND start >= ?"
        " ORDER BY start DESC, id DESC LIMIT ?",
        (automat_id, _iso(od), limit),
    ).fetchall()
    return [{"t": w["start"], "w": w["wynik"], "s": w["czas_s"]} for w in reversed(wiersze)]


def ostatni_przebieg_od(baza: Baza, automat_id: str, od: datetime) -> tuple[str, str] | None:
    """Start i wynik najnowszego przebiegu z okna od `od` albo None."""
    w = baza.polaczenie.execute(
        "SELECT start, wynik FROM przebieg"
        " WHERE automat_id = ? AND start >= ?"
        " ORDER BY start DESC, id DESC LIMIT 1",
        (automat_id, _iso(od)),
    ).fetchone()
    return (str(w["start"]), str(w["wynik"])) if w else None


def ostatni_niepominiety_wynik(baza: Baza, automat_id: str, od: datetime) -> str | None:
    """Wynik najnowszego niepominiętego przebiegu z okna od `od` albo None."""
    w = baza.polaczenie.execute(
        "SELECT wynik FROM przebieg"
        " WHERE automat_id = ? AND start >= ? AND wynik != 'pominiety'"
        " ORDER BY start DESC, id DESC LIMIT 1",
        (automat_id, _iso(od)),
    ).fetchone()
    return str(w["wynik"]) if w else None


def stany_uslug(baza: Baza) -> dict[str, StanUslugi]:
    """Wszystkie zapisane stany usług ciągłych jednym zapytaniem."""
    wynik: dict[str, StanUslugi] = {}
    for w in baza.polaczenie.execute("SELECT * FROM stan_uslugi"):
        od = datetime.fromisoformat(w["od"]) if w["od"] else None
        wynik[str(w["automat_id"])] = StanUslugi(stan=w["stan"], od=od, restarty=int(w["restarty"]))
    return wynik
