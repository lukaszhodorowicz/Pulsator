"""Dane szuflady szczegółów automatu: przebiegi, liczby z 7 dni, przyciski i lista do usunięcia."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from pulsator import strefa
from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from pulsator.napisy import napisy
from pulsator.pora import kiedy_do_panelu
from pulsator.trwa import trwajace_nakladki
from pulsator.widok import TYDZIEN, chwila_danych, stan_automatu_porowego, stan_ciagly
from pulsator.zapytania import liczby_tygodnia, ostatni_przebieg_od
from pulsator.zbieracz import HISTORIA

ILE_PRZEBIEGOW = 30
MAKS_LIMIT = 200


def parametry_stronicowania(zapytanie: Mapping[str, str]) -> tuple[int, int]:
    """Bezpiecznie odczytuje `limit` i `pomin` z parametrów URL (domyślnie 30 i 0)."""
    try:
        limit = int(zapytanie.get("limit", ILE_PRZEBIEGOW))
    except ValueError:
        limit = ILE_PRZEBIEGOW
    try:
        pomin = int(zapytanie.get("pomin", 0))
    except ValueError:
        pomin = 0
    return max(1, min(MAKS_LIMIT, limit)), max(0, pomin)


def _przebieg(p: Przebieg, trwa_od: datetime | None = None) -> dict[str, Any]:
    """Przebieg do listy; przebieg nakładki w toku ma zamiast »ruszył« wynik »trwa«."""
    trwa = trwa_od is not None and p.start == trwa_od and p.koniec is None and p.wynik == "ruszyl"
    return {
        "t": p.start.isoformat(),
        "koniec": p.koniec.isoformat() if p.koniec else None,
        "wynik": "trwa" if trwa else p.wynik,
        "kod": p.kod,
        "czas_s": p.czas_s,
        "powod": p.powod,
    }


def _liczby7(razem: int, udane: int, bledy: int, sredni_s: float | None) -> dict[str, Any]:
    return {
        "razem": razem,
        "udane": udane,
        "bledy": bledy,
        "procent": 100 * udane / (udane + bledy) if udane + bledy else None,
        "sredni_s": sredni_s,
    }


def _przyciski(a: Automat, ostatni: Przebieg | None) -> dict[str, bool]:
    """Które przyciski pokazać; przy automatach spoza Pulsatora bez zmiany poziomu zgody."""
    pulsatora = a.zrodlo == "pulsator"
    return {
        "uruchom": True,
        "wstrzymaj": not a.wstrzymany,
        "wznow": a.wstrzymany,
        "usun": a.wstrzymany,
        "sledz": a.zrodlo == "cron" and not a.sledzony,
        "przestan_sledzic": a.zrodlo == "cron" and a.sledzony,
        "poziom_zgody": pulsatora,
        "zgoda_wyrozniona": pulsatora and ostatni is not None and ostatni.wynik == "zablokowany",
    }


def _do_usuniecia(a: Automat) -> list[str]:
    """Dokładna lista zasobów usuwanych przy potwierdzeniu »Usuń na stałe«."""
    n = napisy()
    if a.zrodlo == "cron":
        systemowe = n["usun_co_cron"].format(polecenie=a.polecenie)
    elif a.zrodlo == "systemd":
        usluga = a.id.removeprefix("systemd:")
        if a.rodzaj == "ciagly":
            systemowe = n["usun_co_systemd_usluga"].format(usluga=usluga)
        else:
            timer = usluga.removesuffix(".service") + ".timer"
            systemowe = n["usun_co_systemd_timer"].format(timer=timer, usluga=usluga)
    elif a.zrodlo == "launchd":
        etykieta = a.id.removeprefix("launchd:")
        systemowe = n["usun_co_launchd"].format(etykieta=etykieta)
    elif a.zrodlo == "harmonogram":
        zadanie = a.id.removeprefix("harmonogram:")
        systemowe = n["usun_co_harmonogram"].format(zadanie=zadanie)
    else:
        systemowe = n["usun_co_pulsator"].format(id=a.id)
    return [systemowe, n["usun_co_baza"]]


def szczegoly_automatu(
    baza: Baza,
    automat_id: str,
    teraz: datetime,
    limit: int = ILE_PRZEBIEGOW,
    pomin: int = 0,
) -> dict[str, Any] | None:
    a = baza.automat(automat_id)
    if a is None:
        return None
    przebiegi_z_zapasem = baza.ostatnie_przebiegi(a.id, limit + 1, pomin=pomin)
    ma_wiecej = len(przebiegi_z_zapasem) > limit
    przebiegi = przebiegi_z_zapasem[:limit]
    if pomin == 0:
        ostatni = przebiegi[0] if przebiegi else None
    else:
        pierwszy = baza.ostatnie_przebiegi(a.id, 1)
        ostatni = pierwszy[0] if pierwszy else None

    if a.rodzaj == "ciagly":
        stan = stan_ciagly(baza.stan_uslugi(a.id))
    else:
        ostatni_w_oknie = ostatni_przebieg_od(baza, a.id, teraz - HISTORIA)
        stan = stan_automatu_porowego(
            baza, a, teraz, chwila_danych(baza, a.zrodlo, teraz), ostatni_w_oknie
        )
    razem, udane, bledy, sredni_s = liczby_tygodnia(baza, teraz - TYDZIEN, [a.id]).get(
        a.id, (0, 0, 0, None)
    )
    nastepny = None if a.wstrzymany or a.rodzaj == "ciagly" else baza.nastepny_termin(a.id, teraz)
    trwa_od = trwajace_nakladki(baza, teraz, a.id).get(a.id)
    return {
        "id": a.id,
        "nazwa": a.nazwa,
        "grupa": a.grupa,
        "kiedy": kiedy_do_panelu(a),
        "zrodlo": a.zrodlo,
        "rodzaj": a.rodzaj,
        "skill": a.skill,
        "co_ma_zrobic": a.co_ma_zrobic,
        "opis": a.opis,
        "poziom_zgody": a.poziom_zgody,
        "wstrzymany": a.wstrzymany,
        "sledzony": a.sledzony,
        "schowany": a.schowany,
        "stan": stan,
        "nastepny": nastepny.isoformat() if nastepny else None,
        "teraz": teraz.isoformat(),
        "strefa": strefa.strefa_komputera(teraz),
        "liczby7": _liczby7(razem, udane, bledy, sredni_s),
        "przebiegi": [_przebieg(p, trwa_od) for p in przebiegi],
        "ma_wiecej": ma_wiecej,
        "koniec_wydruku": ostatni.koniec_wydruku if ostatni else None,
        "przyciski": _przyciski(a, ostatni),
        "do_usuniecia": _do_usuniecia(a),
        "techniczne": {
            "polecenie": a.polecenie,
            "maszyna": a.maszyna,
            "opis_systemu": None,
            "wzor": None,
        },
    }
