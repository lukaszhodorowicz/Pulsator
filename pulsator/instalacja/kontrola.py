"""Sprawdzenie po instalacji: czy usługa panelu działa i czy zbieracz skończył pierwszy obieg."""

from collections.abc import Callable
from datetime import datetime

from pulsator.baza import Baza
from pulsator.instalacja import BladInstalacji, Kontekst, linux, macos
from pulsator.system import Polecenia
from pulsator.zbieracz import ostatni_obieg

LIMIT_STARTU_S = 30
ODSTEP_S = 1.0
LINIE_DZIENNIKA = 15
BRAK_POLECENIA = 127
DZIENNIK_LINUX = ["journalctl", "--user", "-u", linux.JEDNOSTKA]


def usluga_dziala(kontekst: Kontekst, polecenia: Polecenia) -> bool | None:
    """Czy usługa panelu działa; None, gdy na tym systemie nie da się tego sprawdzić."""
    if kontekst.system == "Linux":
        wynik = polecenia.uruchom([*linux.systemctl(kontekst), "is-active", linux.JEDNOSTKA])
        stan = wynik.wyjscie.strip()
        # Bez słowa stanu (brak systemctl albo szyny użytkownika) nie wiadomo, więc nie straszę.
        return stan == "active" if stan and wynik.kod != BRAK_POLECENIA else None
    if kontekst.system == "Darwin":
        etykieta = macos.aktywna_etykieta(kontekst)
        for domena in (f"gui/{kontekst.uid}", f"user/{kontekst.uid}"):
            wynik = polecenia.uruchom(["launchctl", "print", f"{domena}/{etykieta}"])
            if wynik.kod == BRAK_POLECENIA:
                return None
            if wynik.kod == 0:
                return "state = running" in wynik.wyjscie or "pid = " in wynik.wyjscie
        return False
    return None


def zrodlo_dziennika(kontekst: Kontekst) -> str:
    """Gdzie człowiek znajdzie dziennik usługi: polecenie na Linuksie, plik na Macu."""
    if kontekst.system == "Linux":
        return " ".join(DZIENNIK_LINUX)
    if kontekst.system == "Darwin":
        return str(macos.plik_dziennika(kontekst))
    return ""


def dziennik_uslugi(kontekst: Kontekst, polecenia: Polecenia, ile: int) -> list[str]:
    """Ostatnie niepuste linie dziennika usługi: journalctl na Linuksie, plik launchd na Macu."""
    if kontekst.system == "Linux":
        wynik = polecenia.uruchom([*DZIENNIK_LINUX, "-n", str(ile), "--no-pager", "-o", "cat"])
        tekst = wynik.wyjscie if wynik.kod == 0 else ""
    elif kontekst.system == "Darwin":
        try:
            tekst = macos.plik_dziennika(kontekst).read_text(encoding="utf-8", errors="replace")
        except OSError:
            tekst = ""
    else:
        tekst = ""
    return [w.rstrip() for w in tekst.splitlines() if w.strip()][-ile:]


def poczekaj_na_usluge(
    kontekst: Kontekst,
    polecenia: Polecenia,
    baza: Baza,
    od: datetime,
    czekaj: Callable[[float], None],
) -> None:
    """Czeka do 30 s na działającą usługę i obieg zbieracza zapisany po chwili `od`.

    Gdy się nie doczeka, kończy instalację błędem z ostatnimi liniami dziennika usługi.
    """
    dziala: bool | None = None
    for proba in range(LIMIT_STARTU_S + 1):
        if proba:
            czekaj(ODSTEP_S)
        dziala = usluga_dziala(kontekst, polecenia)
        obieg = ostatni_obieg(baza)
        if dziala is not False and obieg is not None and obieg >= od:
            return
    powod = (
        "usługa nie działa"
        if dziala is False
        else "usługa wystartowała, ale zbieracz nie skończył pierwszego obiegu"
    )
    linie = dziennik_uslugi(kontekst, polecenia, LINIE_DZIENNIKA)
    zrodlo = zrodlo_dziennika(kontekst)
    if linie:
        dziennik = f"Ostatnie linie dziennika usługi ({zrodlo}):\n" + "\n".join(linie)
    elif zrodlo:
        dziennik = f"Dziennik usługi jest pusty; sprawdź: {zrodlo}"
    else:
        dziennik = "Na tym systemie nie umiem odczytać dziennika usługi."
    raise BladInstalacji(
        f"Usługa Pulsatora nie wstała w ciągu {LIMIT_STARTU_S} s: {powod}.\n{dziennik}"
    )
