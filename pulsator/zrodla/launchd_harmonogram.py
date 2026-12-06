"""Obliczanie następnego terminu i słownego opisu harmonogramów launchd."""

from calendar import monthrange
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

RegulaKalendarza = Mapping[str, Any]
KalendarzLaunchd = RegulaKalendarza | Sequence[RegulaKalendarza]

DNI_TYGODNIA = {
    0: "niedziela",
    1: "poniedziałek",
    2: "wtorek",
    3: "środa",
    4: "czwartek",
    5: "piątek",
    6: "sobota",
    7: "niedziela",
}
SKROTY_DNI = {
    0: "nd",
    1: "pn",
    2: "wt",
    3: "śr",
    4: "czw",
    5: "pt",
    6: "sob",
    7: "nd",
}
MIESIACE_MIEJSCOWNIK = {
    1: "w styczniu",
    2: "w lutym",
    3: "w marcu",
    4: "w kwietniu",
    5: "w maju",
    6: "w czerwcu",
    7: "w lipcu",
    8: "w sierpniu",
    9: "we wrześniu",
    10: "w październiku",
    11: "w listopadzie",
    12: "w grudniu",
}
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


def _opis_interwalu(sekundy: int) -> str:
    if sekundy < 60:
        return "co sekundę" if sekundy == 1 else f"co {sekundy} s"
    if sekundy % 86400 == 0:
        dni = sekundy // 86400
        return "codziennie" if dni == 1 else f"co {dni} dni"
    if sekundy % 3600 == 0:
        godziny = sekundy // 3600
        return "co godzinę" if godziny == 1 else f"co {godziny} godz."
    if sekundy % 60 == 0:
        minuty = sekundy // 60
        return "co minutę" if minuty == 1 else f"co {minuty} min"
    return f"co {sekundy} s"


def _pora_slowami(godzina: int | None, minuta: int | None) -> str:
    if godzina is not None and minuta is not None:
        return f"{godzina:02d}:{minuta:02d}"
    if godzina is not None:
        return f"{godzina:02d}:xx"
    if minuta is not None:
        return "co godzinę" if minuta == 0 else f"co godzinę (:{minuta:02d})"
    return "co minutę"


def _opis_reguly(regula: RegulaKalendarza) -> str:
    miesiac = _pole(regula, "Month")
    dzien = _pole(regula, "Day")
    dzien_tyg = _pole(regula, "Weekday")
    godzina = _pole(regula, "Hour")
    minuta = _pole(regula, "Minute")
    pora = _pora_slowami(godzina, minuta)

    if miesiac is not None and dzien is not None:
        if dzien_tyg is not None:
            return f"{dzien:02d}.{miesiac:02d} ({DNI_TYGODNIA[dzien_tyg]}) {pora}"
        return f"{dzien:02d}.{miesiac:02d} {pora}"
    if miesiac is not None:
        if dzien_tyg is not None:
            return f"{MIESIACE_MIEJSCOWNIK[miesiac]}, {DNI_TYGODNIA[dzien_tyg]} {pora}"
        if godzina is not None:
            return f"{MIESIACE_MIEJSCOWNIK[miesiac]}, codziennie {pora}"
        return f"{MIESIACE_MIEJSCOWNIK[miesiac]}, {pora}"
    if dzien is not None:
        if dzien_tyg is not None:
            return f"{dzien}. dnia miesiąca ({DNI_TYGODNIA[dzien_tyg]}) {pora}"
        return f"{dzien}. dnia miesiąca {pora}"
    if dzien_tyg is not None:
        return f"{DNI_TYGODNIA[dzien_tyg]} {pora}"
    if godzina is not None:
        return f"codziennie {pora}"
    return pora


def _opis_kalendarza(kalendarz: KalendarzLaunchd) -> str:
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
            zakres = "pn-pt" if dni == [1, 2, 3, 4, 5] else ", ".join(SKROTY_DNI[d] for d in dni)
            return f"{zakres} {_pora_slowami(godz, minu)}"
    return "; ".join(_opis_reguly(r) for r in reguly)


def opis_harmonogramu(
    *,
    kalendarz: KalendarzLaunchd | None = None,
    interwal: int | None = None,
    ciagly: bool = False,
    przy_logowaniu: bool = False,
) -> str:
    """Buduje czytelny opis harmonogramu LaunchAgenta po polsku."""
    czesci: list[str] = []
    if ciagly:
        czesci.append("ciągły")
    else:
        if kalendarz is not None:
            opis_k = _opis_kalendarza(kalendarz)
            if opis_k:
                czesci.append(opis_k)
        if interwal is not None and not isinstance(interwal, bool) and interwal > 0:
            czesci.append(_opis_interwalu(interwal))
    baza = "; ".join(czesci)
    if przy_logowaniu:
        return f"{baza}, przy logowaniu" if baza else "przy logowaniu"
    return baza
