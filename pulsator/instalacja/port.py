"""Port panelu przed założeniem usługi: kto go trzyma i który wolny bierze instalacja zdalna."""

import re
from dataclasses import dataclass, replace

from pulsator.instalacja import BladInstalacji, Kontekst
from pulsator.system import Polecenia

ILE_PORTOW = 10
WZOR_PID = re.compile(r"pid=(\d+)")
WZOR_NAZWY = re.compile(r'\(\("([^"]+)"')


@dataclass(frozen=True)
class Zajety:
    """Proces, który słucha na porcie; `pulsator` mówi, czy to panel Pulsatora."""

    opis: str
    pulsator: bool


def _proces(polecenia: Polecenia, pid: str | None, nazwa: str) -> Zajety:
    """Opis procesu z jego pełnego polecenia (ps); bez numeru zostaje sama nazwa."""
    if pid is None:
        return Zajety(nazwa or "proces innego użytkownika", False)
    wynik = polecenia.uruchom(["ps", "-o", "args=", "-p", pid])
    polecenie = wynik.wyjscie.strip() if wynik.kod == 0 else ""
    slowa = polecenie.split()
    pulsator = "pulsator" in polecenie and "panel" in slowa
    return Zajety(f"{polecenie or nazwa or 'nieznany proces'} (PID {pid})", pulsator)


def _z_ss(polecenia: Polecenia, port: int) -> Zajety | None | bool:
    """Linux: `ss` z filtrem portu; False, gdy `ss` nie ma albo odmówił."""
    wynik = polecenia.uruchom(["ss", "-H", "-ltnp", "sport", "=", f":{port}"])
    if wynik.kod != 0:
        return False
    linie = [w for w in wynik.wyjscie.splitlines() if w.strip()]
    if not linie:
        return None
    pid = WZOR_PID.search(linie[0])
    nazwa = WZOR_NAZWY.search(linie[0])
    return _proces(polecenia, pid.group(1) if pid else None, nazwa.group(1) if nazwa else "")


def _z_lsof(polecenia: Polecenia, port: int) -> Zajety | None:
    """Mac (i Linux bez `ss`): `lsof` podaje numer i nazwę procesu w liniach p… i c…."""
    wynik = polecenia.uruchom(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"])
    pola = {w[0]: w[1:] for w in reversed(wynik.wyjscie.splitlines()) if w[:1] in ("p", "c")}
    if wynik.kod != 0 or "p" not in pola:
        return None
    return _proces(polecenia, pola["p"], pola.get("c", ""))


def kto_trzyma(kontekst: Kontekst, polecenia: Polecenia, port: int) -> Zajety | None:
    """Proces słuchający na porcie albo None, gdy port jest wolny lub nie da się tego sprawdzić.

    Windows pomijam: tam nie odróżnię panelu Pulsatora od innego programu w Pythonie.
    """
    if kontekst.system == "Linux":
        z_ss = _z_ss(polecenia, port)
        if not isinstance(z_ss, bool):
            return z_ss
    if kontekst.system in ("Linux", "Darwin"):
        return _z_lsof(polecenia, port)
    return None


def wybierz_port(
    kontekst: Kontekst, polecenia: Polecenia, zdalny: bool
) -> tuple[Kontekst, str | None]:
    """Kontekst z portem, na którym panel wstanie, i zdanie o zmianie portu (albo None).

    Port wolny albo trzymany przez panel Pulsatora (ponowna instalacja) zostaje. Zajęty przez
    coś innego: instalacja zdalna bierze pierwszy wolny z dziesięciu kolejnych, zwykła kończy
    się błędem, zanim powstanie usługa. Obcego procesu nie ruszam.
    """
    port = kontekst.port
    kto = kto_trzyma(kontekst, polecenia, port)
    if kto is None or kto.pulsator:
        return kontekst, None
    if not zdalny:
        raise BladInstalacji(
            f"Port {port} jest zajęty przez inny program: {kto.opis}.\n"
            "Usługi nie zakładam. Zwolnij ten port albo podaj inny:"
            " pulsator zainstaluj --port <numer>"
        )
    ostatni = port + ILE_PORTOW - 1
    for kandydat in range(port + 1, ostatni + 1):
        inny = kto_trzyma(kontekst, polecenia, kandydat)
        if inny is None or inny.pulsator:
            zdanie = (
                f"Port {port} zajmuje inny program ({kto.opis}), więc panel dostaje"
                f" pierwszy wolny port: {kandydat}."
            )
            return replace(kontekst, port=kandydat), zdanie
    raise BladInstalacji(
        f"Port {port} jest zajęty przez inny program ({kto.opis}), a porty do {ostatni}"
        " też są zajęte.\nZwolnij któryś z nich i powtórz instalację."
    )
