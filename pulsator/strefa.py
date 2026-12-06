"""Nazwa strefy czasowej komputera (IANA), w której cron i inne harmonogramy liczą pory."""

import os
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

LOCALTIME = Path("/etc/localtime")
PLIK_STREFY = Path("/etc/timezone")
ZNACZNIK = "zoneinfo/"
PRZEDROSTKI = ("posix/", "right/")


def _poprawna(nazwa: str) -> str | None:
    nazwa = nazwa.strip().lstrip(":")
    if ZNACZNIK in nazwa:
        nazwa = nazwa.split(ZNACZNIK, 1)[1]
    for przedrostek in PRZEDROSTKI:
        nazwa = nazwa.removeprefix(przedrostek)
    if not nazwa or nazwa.startswith("/"):
        return None
    try:
        ZoneInfo(nazwa)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None
    return nazwa


def _z_przesuniecia(przesuniecie: timedelta | None) -> str:
    """Etc/GMT±N dla pełnych godzin (znak odwrócony, jak w bazie stref), inaczej ±HH:MM."""
    minuty = int((przesuniecie or timedelta()).total_seconds() // 60)
    if minuty % 60 == 0:
        godziny = minuty // 60
        return "Etc/GMT" if godziny == 0 else f"Etc/GMT{-godziny:+d}"
    znak = "+" if minuty >= 0 else "-"
    return f"{znak}{abs(minuty) // 60:02d}:{abs(minuty) % 60:02d}"


def strefa_komputera(
    teraz: datetime,
    srodowisko: Mapping[str, str] | None = None,
    localtime: Path = LOCALTIME,
    plik_strefy: Path = PLIK_STREFY,
    lokalnie: Callable[[datetime], datetime] = lambda t: t.astimezone(),
) -> str:
    """Strefa z TZ, dowiązania /etc/localtime albo /etc/timezone; bez nazwy samo przesunięcie."""
    env = os.environ if srodowisko is None else srodowisko
    kandydaci: list[str] = []
    if env.get("TZ"):
        kandydaci.append(env["TZ"])
    if localtime.is_symlink():
        kandydaci.append(str(localtime.readlink()))
    if plik_strefy.is_file():
        kandydaci.append(plik_strefy.read_text(encoding="utf-8", errors="replace"))
    for kandydat in kandydaci:
        nazwa = _poprawna(kandydat)
        if nazwa:
            return nazwa
    return _z_przesuniecia(lokalnie(teraz).utcoffset())
