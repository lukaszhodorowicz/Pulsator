"""Dane szuflady szczegółów automatu: przebiegi, liczby z 7 dni, przyciski i lista do usunięcia."""

from datetime import datetime
from typing import Any

from pulsator import strefa
from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from pulsator.napisy import napisy
from pulsator.widok import _automat as dane_wiersza

ILE_PRZEBIEGOW = 30


def _przebieg(p: Przebieg) -> dict[str, Any]:
    return {
        "t": p.start.isoformat(),
        "koniec": p.koniec.isoformat() if p.koniec else None,
        "wynik": p.wynik,
        "kod": p.kod,
        "czas_s": p.czas_s,
        "powod": p.powod,
    }


def _liczby7(wiersz: dict[str, Any]) -> dict[str, Any]:
    udane, bledy = wiersz["ok7"], wiersz["bledy7"]
    return {
        "razem": wiersz["razem7"],
        "udane": udane,
        "bledy": bledy,
        "procent": 100 * udane / (udane + bledy) if udane + bledy else None,
        "sredni_s": wiersz["sredni_s"],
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


def szczegoly_automatu(baza: Baza, automat_id: str, teraz: datetime) -> dict[str, Any] | None:
    a = baza.automat(automat_id)
    if a is None:
        return None
    wiersz = dane_wiersza(baza, a, teraz)
    przebiegi = baza.ostatnie_przebiegi(a.id, ILE_PRZEBIEGOW)
    ostatni = przebiegi[0] if przebiegi else None
    return {
        "id": a.id,
        "nazwa": a.nazwa,
        "grupa": a.grupa,
        "kiedy": a.harmonogram_slowami,
        "zrodlo": a.zrodlo,
        "rodzaj": a.rodzaj,
        "skill": a.skill,
        "co_ma_zrobic": a.co_ma_zrobic,
        "opis": a.opis,
        "poziom_zgody": a.poziom_zgody,
        "wstrzymany": a.wstrzymany,
        "sledzony": a.sledzony,
        "schowany": a.schowany,
        "stan": wiersz["stan"],
        "nastepny": wiersz["nastepny"],
        "teraz": teraz.isoformat(),
        "strefa": strefa.strefa_komputera(teraz),
        "liczby7": _liczby7(wiersz),
        "przebiegi": [_przebieg(p) for p in przebiegi],
        "koniec_wydruku": ostatni.koniec_wydruku if ostatni else None,
        "przyciski": _przyciski(a, ostatni),
        "do_usuniecia": _do_usuniecia(a),
        "techniczne": {
            "polecenie": a.polecenie,
            "maszyna": a.maszyna,
            "opis_systemu": wiersz.get("opis_systemu"),
            "wzor": wiersz.get("wzor"),
        },
    }
