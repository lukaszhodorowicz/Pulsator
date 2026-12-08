"""Obliczanie następnego terminu i słownego opisu harmonogramów launchd."""

from calendar import monthrange
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from pulsator.napisy import napisy
from pulsator.zrodla.wzor_crona import JEZYK_OPISU

RegulaKalendarza = Mapping[str, Any]
KalendarzLaunchd = RegulaKalendarza | Sequence[RegulaKalendarza]

ZAKRESY = {
    "Month": (1, 12),
    "Day": (1, 31),
    "Weekday": (0, 7),
    "Hour": (0, 23),
    "Minute": (0, 59),
}


def _lista_regul(kalendarz: KalendarzLaunchd | None) -> list[RegulaKalendarza]:
    if kalendarz is None:
        return []
    if isinstance(kalendarz, Mapping):
        return [kalendarz]
    return [r for r in kalendarz if isinstance(r, Mapping)]


def _pole(regula: RegulaKalendarza, klucz: str) -> int | None:
    wartosc = regula.get(klucz)
    if isinstance(wartosc, bool) or not isinstance(wartosc, int):
        return None
    dol, gora = ZAKRESY[klucz]
    return wartosc if dol <= wartosc <= gora else None


def _poprawna_regula(regula: RegulaKalendarza) -> bool:
    for klucz in ZAKRESY:
        if klucz in regula and _pole(regula, klucz) is None:
            return False
    return True


def _nastepny_miesiac(chwila: datetime) -> datetime:
    if chwila.month == 12:
        return chwila.replace(year=chwila.year + 1, month=1, day=1, hour=0, minute=0)
    return chwila.replace(month=chwila.month + 1, day=1, hour=0, minute=0)


def _nastepny_dla_reguly(regula: RegulaKalendarza, teraz: datetime) -> datetime | None:
    if not _poprawna_regula(regula):
        return None
    miesiac = _pole(regula, "Month")
    dzien = _pole(regula, "Day")
    dzien_tyg = _pole(regula, "Weekday")
    cel_tyg = (dzien_tyg - 1) % 7 if dzien_tyg is not None else None
    godzina = _pole(regula, "Hour")
    minuta = _pole(regula, "Minute")

    k = teraz.replace(second=0, microsecond=0) + timedelta(minutes=1)
    granica = k.year + 9
    while k.year <= granica:
        if miesiac is not None and k.month != miesiac:
            rok = k.year if k.month < miesiac else k.year + 1
            k = k.replace(year=rok, month=miesiac, day=1, hour=0, minute=0)
            continue
        if dzien is not None and k.day != dzien:
            dni_w_mies = monthrange(k.year, k.month)[1]
            if k.day < dzien <= dni_w_mies:
                k = k.replace(day=dzien, hour=0, minute=0)
            else:
                k = _nastepny_miesiac(k)
            continue
        if cel_tyg is not None and k.weekday() != cel_tyg:
            przesuniecie = (cel_tyg - k.weekday()) % 7
            k = (k + timedelta(days=przesuniecie)).replace(hour=0, minute=0)
            continue
        if godzina is not None and k.hour != godzina:
            if k.hour < godzina:
                k = k.replace(hour=godzina, minute=0)
            else:
                k = (k + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if minuta is not None and k.minute != minuta:
            if k.minute < minuta:
                k = k.replace(minute=minuta)
            else:
                k = (k + timedelta(hours=1)).replace(minute=0)
            continue
        return k
    return None


def nastepny_termin_kalendarza(
    kalendarz: KalendarzLaunchd | None, teraz: datetime
) -> datetime | None:
    """Zwraca najbliższy przyszły termin ze StartCalendarInterval (słownik lub lista)."""
    terminy = [t for r in _lista_regul(kalendarz) if (t := _nastepny_dla_reguly(r, teraz))]
    return min(terminy) if terminy else None


def nastepny_termin_interwalu(
    interwal: int | None, teraz: datetime, ostatni: datetime | None = None
) -> datetime | None:
    """Zwraca najbliższy przyszły termin ze StartInterval w sekundach."""
    if interwal is None or isinstance(interwal, bool) or interwal <= 0:
        return None
    krok = timedelta(seconds=interwal)
    if ostatni is None or ostatni > teraz:
        return teraz + krok
    uplynelo = (teraz - ostatni).total_seconds()
    kroki = int(uplynelo // interwal) + 1
    return ostatni + timedelta(seconds=kroki * interwal)


def _opis_interwalu(n: dict[str, str], sekundy: int) -> str:
    if sekundy < 60:
        return n["kiedy_co_sekunde"] if sekundy == 1 else n["kiedy_co_n_s"].format(n=sekundy)
    if sekundy % 86400 == 0:
        dni = sekundy // 86400
        return n["kiedy_co_dzien"] if dni == 1 else n["kiedy_co_n_dni"].format(n=dni)
    if sekundy % 3600 == 0:
        godziny = sekundy // 3600
        return n["kiedy_co_godzine"] if godziny == 1 else n["kiedy_co_n_godz"].format(n=godziny)
    if sekundy % 60 == 0:
        minuty = sekundy // 60
        return n["kiedy_co_minute"] if minuty == 1 else n["kiedy_co_n_min"].format(n=minuty)
    return n["kiedy_co_n_s"].format(n=sekundy)


def _pora_slowami(n: dict[str, str], godzina: int | None, minuta: int | None) -> str:
    if godzina is not None and minuta is not None:
        return f"{godzina:02d}:{minuta:02d}"
    if godzina is not None:
        return f"{godzina:02d}:xx"
    if minuta is not None:
        if minuta == 0:
            return n["kiedy_co_godzine"]
        return n["kiedy_co_godzine_od"].format(minuta=f"{minuta:02d}")
    return n["kiedy_co_minute"]


def _opis_reguly(n: dict[str, str], regula: RegulaKalendarza) -> str:
    miesiac = _pole(regula, "Month")
    dzien = _pole(regula, "Day")
    dzien_tyg = _pole(regula, "Weekday")
    godzina = _pole(regula, "Hour")
    pora = _pora_slowami(n, godzina, _pole(regula, "Minute"))
    tydzien = n[f"kiedy_dzien_tygodnia_{dzien_tyg % 7}"] if dzien_tyg is not None else None

    if miesiac is not None and dzien is not None:
        data = {"dzien": f"{dzien:02d}", "miesiac": f"{miesiac:02d}", "pora": pora}
        if tydzien is not None:
            return n["kiedy_data_dzien_tygodnia"].format(dzien_tygodnia=tydzien, **data)
        return n["kiedy_data"].format(**data)
    if miesiac is not None:
        w_miesiacu = n[f"kiedy_w_miesiacu_{miesiac}"]
        if tydzien is not None:
            return n["kiedy_miesiac_dzien_tygodnia"].format(
                w_miesiacu=w_miesiacu, dzien_tygodnia=tydzien, pora=pora
            )
        if godzina is not None:
            return n["kiedy_miesiac_codziennie"].format(w_miesiacu=w_miesiacu, pora=pora)
        return n["kiedy_miesiac_pora"].format(w_miesiacu=w_miesiacu, pora=pora)
    if dzien is not None:
        if tydzien is not None:
            return n["kiedy_dzien_miesiaca_tydzien"].format(
                dzien=dzien, dzien_tygodnia=tydzien, pora=pora
            )
        if godzina is not None:
            return n["kiedy_dzien_miesiaca"].format(dzien=dzien, godzina=pora)
        return n["kiedy_dzien_miesiaca_pora"].format(dzien=dzien, pora=pora)
    if tydzien is not None:
        return n["kiedy_dzien_tygodnia_pora"].format(dzien_tygodnia=tydzien, pora=pora)
    if godzina is not None:
        return n["kiedy_codziennie"].format(godzina=pora)
    return pora


def _opis_kalendarza(n: dict[str, str], kalendarz: KalendarzLaunchd) -> str:
    reguly = _lista_regul(kalendarz)
    if not reguly:
        return ""
    if len(reguly) > 1 and all(
        _pole(r, "Weekday") is not None and _pole(r, "Month") is None and _pole(r, "Day") is None
        for r in reguly
    ):
        pory = {(_pole(r, "Hour"), _pole(r, "Minute")) for r in reguly}
        if len(pory) == 1:
            godz, minu = next(iter(pory))
            dni = sorted({(_pole(r, "Weekday") or 0) % 7 for r in reguly})
            skroty = (
                n["kiedy_skrot_robocze"]
                if dni == [1, 2, 3, 4, 5]
                else ", ".join(n[f"kiedy_skrot_{d}"] for d in dni)
            )
            return n["kiedy_skroty"].format(skroty=skroty, pora=_pora_slowami(n, godz, minu))
    return "; ".join(_opis_reguly(n, r) for r in reguly)


def opis_harmonogramu(
    *,
    kalendarz: KalendarzLaunchd | None = None,
    interwal: int | None = None,
    ciagly: bool = False,
    przy_logowaniu: bool = False,
    jezyk: str = JEZYK_OPISU,
) -> str:
    """Buduje czytelny opis harmonogramu LaunchAgenta (do bazy po polsku)."""
    n = napisy(jezyk)
    czesci: list[str] = []
    if ciagly:
        czesci.append(n["kiedy_ciagly"])
    else:
        if kalendarz is not None:
            opis_k = _opis_kalendarza(n, kalendarz)
            if opis_k:
                czesci.append(opis_k)
        if interwal is not None and not isinstance(interwal, bool) and interwal > 0:
            czesci.append(_opis_interwalu(n, interwal))
    baza = "; ".join(czesci)
    if przy_logowaniu:
        if baza:
            return n["kiedy_z_logowaniem"].format(baza=baza)
        return n["kiedy_przy_logowaniu"]
    return baza
