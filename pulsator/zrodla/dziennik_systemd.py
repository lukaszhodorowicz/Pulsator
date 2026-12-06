"""Składanie przebiegów usługi systemd z wierszy dziennika `journalctl -o json`."""

import json
import re
from datetime import UTC, datetime
from typing import Any

from pulsator.model import Przebieg

WIERSZE_WYDRUKU = 5
_KOD = re.compile(r"status=(\d+)")


def _tekst(wartosc: Any) -> str:
    """MESSAGE bywa tekstem albo listą bajtów (gdy nie jest poprawnym UTF-8)."""
    if isinstance(wartosc, list):
        return bytes(int(b) for b in wartosc).decode("utf-8", "replace")
    return str(wartosc or "")


def _chwila(wpis: dict[str, Any]) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(wpis["__REALTIME_TIMESTAMP"]) / 1_000_000, UTC)
    except (KeyError, ValueError, TypeError):
        return None


def _od_menedzera(wpis: dict[str, Any]) -> bool:
    """Komunikat menedżera systemd, a nie wydruk samej usługi."""
    return wpis.get("SYSLOG_IDENTIFIER") == "systemd" or wpis.get("_COMM") == "systemd"


def _bez_jednostki(tekst: str, jednostka: str) -> str:
    przedrostek = f"{jednostka}: "
    return tekst[len(przedrostek) :] if tekst.startswith(przedrostek) else tekst


def _zamknij(p: Przebieg, koniec: datetime, wynik: str, wydruk: list[str]) -> None:
    p.koniec = koniec
    p.wynik = "udany" if wynik == "udany" else "blad"
    p.czas_s = (koniec - p.start).total_seconds()
    if wydruk:
        p.koniec_wydruku = "\n".join(wydruk[-WIERSZE_WYDRUKU:])


def przebiegi_z_dziennika(
    wydruk_json: str, automat_id: str, jednostka: str, od: datetime
) -> list[Przebieg]:
    """Starting = start, Finished albo Deactivated successfully = udany, Failed = blad."""
    wynik: list[Przebieg] = []
    otwarty: Przebieg | None = None
    wydruk: list[str] = []
    for linia in wydruk_json.splitlines():
        try:
            wpis = json.loads(linia)
        except json.JSONDecodeError:
            continue
        if not isinstance(wpis, dict):
            continue
        chwila = _chwila(wpis)
        if chwila is None:
            continue
        tekst = _tekst(wpis.get("MESSAGE"))
        if not _od_menedzera(wpis):
            if otwarty is not None:
                wydruk.append(tekst)
            continue
        komunikat = _bez_jednostki(tekst, jednostka)
        if komunikat.startswith("Starting "):
            otwarty = Przebieg(automat_id=automat_id, start=chwila, wynik="ruszyl")
            wynik.append(otwarty)
            wydruk = []
        elif otwarty is None:
            continue
        elif (m := _KOD.search(komunikat)) and "exited" in komunikat:
            otwarty.kod = int(m.group(1))
        elif komunikat.startswith("Finished ") or komunikat.startswith("Deactivated successfully"):
            _zamknij(otwarty, chwila, "udany", wydruk)
            if otwarty.kod is None:
                otwarty.kod = 0
            otwarty = None
        elif komunikat.startswith("Failed"):
            _zamknij(otwarty, chwila, "blad", wydruk)
            otwarty.powod = komunikat
            otwarty = None
    return [p for p in wynik if p.start >= od]
