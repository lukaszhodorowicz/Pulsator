"""Angielskie drugie nazwy poleceń, flag i czynności CLI oraz budowa parsera w wybranym języku."""

import argparse
from typing import Any

from pulsator.napisy import napisy
from pulsator.napisy.jezyk import biezacy_jezyk

# Polska nazwa → angielska. Pulsator zapisuje i wysyła dalej tylko polskie nazwy (crontab, SSH).
POLECENIA = {
    "zainstaluj": "install",
    "odinstaluj": "uninstall",
    "haslo": "password",
    "zbieraj": "collect",
    "uruchom": "run",
    "stan": "status",
    "automat": "job",
    "akcja": "action",
    "akcja-wszystkie": "action-all",
    "skille": "skills",
    "nowy": "new",
    "komputer": "computer",
}
CZYNNOSCI_KOMPUTERA = {"dodaj": "add", "lista": "list", "zaktualizuj": "update", "usun": "remove"}
FLAGI = {
    "--nazwa": "--name",
    "--odinstaluj": "--uninstall",
    "--zdalny": "--remote",
    "--jezyk": "--lang",
    "--limit-min": "--timeout-min",
    "--grupa": "--group",
    "--pomin": "--skip",
}
CZYNNOSCI = {
    "uruchom": "run",
    "wstrzymaj": "pause",
    "wznow": "resume",
    "usun": "remove",
    "sledz": "track",
    "grupa": "group",
}


def _odwrotnie(slownik: dict[str, str]) -> dict[str, str]:
    return {en: pl for pl, en in slownik.items()}


_PL_POLECENIA = _odwrotnie(POLECENIA)
_PL_CZYNNOSCI_KOMPUTERA = _odwrotnie(CZYNNOSCI_KOMPUTERA)
_PL_CZYNNOSCI = _odwrotnie(CZYNNOSCI)


def po_polsku(arg: argparse.Namespace) -> argparse.Namespace:
    """Zamienia angielskie nazwy polecenia, czynności komputera i czynności akcji na polskie."""
    for pole, slownik in (
        ("polecenie", _PL_POLECENIA),
        ("czynnosc_komputera", _PL_CZYNNOSCI_KOMPUTERA),
        ("czynnosc", _PL_CZYNNOSCI),
    ):
        wartosc = getattr(arg, pole, None)
        if isinstance(wartosc, str):
            setattr(arg, pole, slownik.get(wartosc, wartosc))
    return arg


def _formater(uzycie: str) -> type[argparse.HelpFormatter]:
    class Formater(argparse.HelpFormatter):
        """Pomoc argparse z przedrostkiem użycia w języku Pulsatora."""

        def add_usage(self, usage: Any, actions: Any, groups: Any, prefix: Any = None) -> None:
            super().add_usage(usage, actions, groups, uzycie if prefix is None else prefix)

    return Formater


class Budowa:
    """Parser w jednym języku: angielski stawia angielskie nazwy pierwsze, polski polskie."""

    def __init__(self, jezyk: str | None = None) -> None:
        self.jezyk = jezyk or biezacy_jezyk()
        self.n = napisy(self.jezyk)

    def pomoc(self, klucz: str) -> str:
        return self.n["cli_pomoc_" + klucz]

    def metavar(self, klucz: str) -> str:
        return self.n["cli_metavar_" + klucz]

    def _nazwy(self, pl: str, slownik: dict[str, str]) -> list[str]:
        en = slownik.get(pl)
        if en is None:
            return [pl]
        return [en, pl] if self.jezyk == "en" else [pl, en]

    def _uzupelnij(self, parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
        parser.add_argument("-h", "--help", action="help", help=self.pomoc("help"))
        parser._positionals.title = self.n["cli_tytul_pozycyjne"]
        parser._optionals.title = self.n["cli_tytul_opcje"]
        return parser

    def glowny(self) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog="pulsator",
            description=self.pomoc("opis"),
            add_help=False,
            formatter_class=_formater(self.n["cli_uzycie"]),
        )
        return self._uzupelnij(parser)

    def podpolecenia(
        self, parser: argparse.ArgumentParser, dest: str, wymagane: bool, metavar: str
    ) -> Any:
        return parser.add_subparsers(dest=dest, required=wymagane, metavar=self.metavar(metavar))

    def polecenie(
        self, pod: Any, pl: str, klucz: str | None = None, komputera: bool = False
    ) -> argparse.ArgumentParser:
        """Podpolecenie z angielską i polską nazwą; pomoc i opis z napisów (klucz cli_pomoc_…)."""
        nazwy = self._nazwy(pl, CZYNNOSCI_KOMPUTERA if komputera else POLECENIA)
        tekst = self.pomoc(klucz or pl.replace("-", "_"))
        parser = pod.add_parser(
            nazwy[0],
            aliases=nazwy[1:],
            help=tekst,
            description=tekst,
            add_help=False,
            formatter_class=_formater(self.n["cli_uzycie"]),
        )
        return self._uzupelnij(parser)

    def flaga(self, parser: argparse.ArgumentParser, pl: str, **opcje: Any) -> None:
        """Flaga z polską i angielską nazwą; wartość zawsze pod polską nazwą (dest)."""
        opcje.setdefault("dest", pl.removeprefix("--").replace("-", "_"))
        parser.add_argument(*self._nazwy(pl, FLAGI), **opcje)
