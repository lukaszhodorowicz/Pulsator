"""Uruchamianie poleceń Pulsatora na zdalnym komputerze przez SSH bez pytania o hasło."""

import re
import shlex
from collections.abc import Sequence
from dataclasses import dataclass

from pulsator.napisy import napisy
from pulsator.system import Polecenia

LIMIT_POLACZENIA_S = 10
LIMIT_POLECENIA_S = 30.0
WZOR_ADRESU_SSH = re.compile(
    r"\A(?:[A-Za-z0-9_][A-Za-z0-9._-]{0,63}@)?[A-Za-z0-9][A-Za-z0-9._-]{0,252}\Z"
)


class BladAdresuSsh(ValueError):
    """Adres SSH nie pasuje do bezpiecznego wzorca (nazwa z ~/.ssh/config albo user@host)."""


@dataclass(frozen=True)
class WynikSsh:
    """Wynik pojedynczego polecenia wykonanego przez SSH."""

    kod: int
    stdout: str
    stderr: str
    przekroczony_czas: bool = False


def sprawdz_adres(adres: str) -> str:
    """Sprawdza adres SSH (host z ~/.ssh/config albo użytkownik@host, bez znaków powłoki)."""
    if not isinstance(adres, str) or not WZOR_ADRESU_SSH.fullmatch(adres):
        raise BladAdresuSsh(napisy()["ssh_zly_adres"])
    return adres


def zacytuj_polecenie(argumenty: Sequence[str]) -> str:
    """Łączy argumenty zdalnego polecenia, cytując każdy osobno przez shlex.quote."""
    return " ".join(shlex.quote(arg) for arg in argumenty)


def polecenie_pulsatora(argumenty: Sequence[str], program: str = "pulsator") -> str:
    """Buduje zacytowane wywołanie Pulsatora z ~/.local/bin w PATH i XDG_RUNTIME_DIR dla busa."""
    wywolanie = zacytuj_polecenie([program, *argumenty])
    return (
        'PATH="$HOME/.local/bin:$PATH"; export PATH; '
        '[ -n "${XDG_RUNTIME_DIR:-}" ] || [ ! -d "/run/user/$(id -u)" ] '
        '|| export XDG_RUNTIME_DIR="/run/user/$(id -u)"; ' + wywolanie
    )


def zbuduj_polecenie_ssh(
    adres: str,
    zdalne_polecenie: str,
    *,
    limit_polaczenia_s: int = LIMIT_POLACZENIA_S,
    bez_wejscia: bool = True,
) -> list[str]:
    """Buduje argv dla ssh z BatchMode=yes, ConnectTimeout i bez pytania o hasło."""
    sprawdz_adres(adres)
    polecenie = [
        "ssh",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        f"ConnectTimeout={limit_polaczenia_s}",
    ]
    if bez_wejscia:
        polecenie.append("-n")
    polecenie.extend(["--", adres, zdalne_polecenie])
    return polecenie


def uruchom_ssh(
    polecenia: Polecenia,
    adres: str,
    argumenty: Sequence[str],
    *,
    limit_s: float = LIMIT_POLECENIA_S,
    limit_polaczenia_s: int = LIMIT_POLACZENIA_S,
    wejscie: str | None = None,
    kodowanie: str | None = None,
) -> WynikSsh:
    """Uruchamia dowolne polecenie (lista argumentów cytowana shlex.quote) przez SSH.

    `kodowanie` (np. "latin-1" dla danych binarnych na wejściu) trafia do `Polecenia.uruchom`.
    """
    zdalne = zacytuj_polecenie(argumenty)
    polecenie = zbuduj_polecenie_ssh(
        adres,
        zdalne,
        limit_polaczenia_s=limit_polaczenia_s,
        bez_wejscia=wejscie is None,
    )
    wynik = polecenia.uruchom(polecenie, kodowanie=kodowanie, limit_s=limit_s, wejscie=wejscie)
    return WynikSsh(
        kod=wynik.kod,
        stdout=wynik.wyjscie,
        stderr=wynik.blad,
        przekroczony_czas=wynik.przekroczony_czas,
    )


def uruchom_pulsator(
    polecenia: Polecenia,
    adres: str,
    argumenty: Sequence[str],
    *,
    program: str = "pulsator",
    limit_s: float = LIMIT_POLECENIA_S,
    limit_polaczenia_s: int = LIMIT_POLACZENIA_S,
    wejscie: str | None = None,
) -> WynikSsh:
    """Uruchamia polecenie Pulsatora na zdalnym komputerze przez SSH z limitem czasu."""
    zdalne = polecenie_pulsatora(argumenty, program=program)
    polecenie = zbuduj_polecenie_ssh(
        adres,
        zdalne,
        limit_polaczenia_s=limit_polaczenia_s,
        bez_wejscia=wejscie is None,
    )
    wynik = polecenia.uruchom(polecenie, limit_s=limit_s, wejscie=wejscie)
    return WynikSsh(
        kod=wynik.kod,
        stdout=wynik.wyjscie,
        stderr=wynik.blad,
        przekroczony_czas=wynik.przekroczony_czas,
    )
