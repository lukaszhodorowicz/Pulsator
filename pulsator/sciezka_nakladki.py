"""Pełna ścieżka programu w wierszu crona z nakładką: cron nie ma `~/.local/bin` w PATH."""

import re
import shlex

from pulsator.zrodla.cron import rozbierz_wiersz_crona

GOLA_NAKLADKA = re.compile(r"pulsator(?=\s+uruchom\s)")


def wywolanie_nakladki(program: str, automat_id: str) -> str:
    """Polecenie `<program> uruchom <id>` do wiersza crona, z cudzysłowami gdy trzeba."""
    return shlex.join([program, "uruchom", automat_id])


def czy_pelna_sciezka(program: str) -> bool:
    """Prawda, gdy program jest ścieżką, a nie samą nazwą szukaną w PATH."""
    return "/" in program or "\\" in program


def wiersz_z_pelna_sciezka(wiersz: str, program: str) -> str:
    """Wiersz z nakładką wołaną samą nazwą `pulsator` dostaje pełną ścieżkę; inne bez zmian."""
    if not czy_pelna_sciezka(program):
        return wiersz
    rozbity = rozbierz_wiersz_crona(wiersz)
    if rozbity is None or not rozbity.nakladka:
        return wiersz
    reszta = wiersz[len(rozbity.prefiks) :]
    if not GOLA_NAKLADKA.match(reszta):
        return wiersz
    return f"{rozbity.prefiks}{shlex.quote(program)}{reszta[len('pulsator') :]}"
