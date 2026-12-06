"""Sterowanie automatem systemd użytkownika: start usługi, stop i disable timera, enable i start."""

import json
from dataclasses import dataclass

from pulsator.model import Automat
from pulsator.sterowanie import wykonaj
from pulsator.system import Polecenia
from pulsator.zrodla.systemd import SYSTEMCTL


@dataclass
class SterownikSystemd:
    polecenia: Polecenia

    @staticmethod
    def _usluga(automat: Automat) -> str:
        return automat.id.removeprefix("systemd:")

    def _cel(self, automat: Automat) -> str:
        """Timer usługi porowej (po polu activates, inaczej <usługa>.timer); usługa ciągła sama."""
        usluga = self._usluga(automat)
        if automat.rodzaj == "ciagly":
            return usluga
        wynik = self.polecenia.uruchom([*SYSTEMCTL, "list-timers", "--all", "-o", "json"])
        try:
            timery = json.loads(wynik.wyjscie) if wynik.kod == 0 else []
        except json.JSONDecodeError:
            timery = []
        for timer in timery if isinstance(timery, list) else []:
            if isinstance(timer, dict) and timer.get("activates") == usluga and timer.get("unit"):
                return str(timer["unit"])
        return usluga.removesuffix(".service") + ".timer"

    def uruchom(self, automat: Automat) -> None:
        """--no-block: usługa typu oneshot nie trzyma panelu do końca przebiegu."""
        wykonaj(self.polecenia, [*SYSTEMCTL, "start", "--no-block", self._usluga(automat)])

    def wstrzymaj(self, automat: Automat) -> None:
        cel = self._cel(automat)
        wykonaj(self.polecenia, [*SYSTEMCTL, "stop", cel])
        wykonaj(self.polecenia, [*SYSTEMCTL, "disable", cel])

    def wznow(self, automat: Automat) -> None:
        cel = self._cel(automat)
        wykonaj(self.polecenia, [*SYSTEMCTL, "enable", cel])
        wykonaj(self.polecenia, [*SYSTEMCTL, "start", cel])
