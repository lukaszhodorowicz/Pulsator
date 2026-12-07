"""Obsługa zdalnych komputerów Pulsatora przez SSH."""

from pulsator.zdalne.ssh import (
    LIMIT_POLACZENIA_S,
    LIMIT_POLECENIA_S,
    BladAdresuSsh,
    WynikSsh,
    polecenie_pulsatora,
    sprawdz_adres,
    uruchom_pulsator,
    uruchom_ssh,
    zacytuj_polecenie,
    zbuduj_polecenie_ssh,
)

__all__ = [
    "BladAdresuSsh",
    "LIMIT_POLACZENIA_S",
    "LIMIT_POLECENIA_S",
    "WynikSsh",
    "polecenie_pulsatora",
    "sprawdz_adres",
    "uruchom_pulsator",
    "uruchom_ssh",
    "zacytuj_polecenie",
    "zbuduj_polecenie_ssh",
]
