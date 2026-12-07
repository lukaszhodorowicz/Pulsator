"""Pomocnik testów instalacji na Macu: udawany launchctl, który pamięta załadowane usługi."""

from dataclasses import dataclass, field
from pathlib import Path

from pulsator.system import UdawanePolecenia, WynikPolecenia

OK = WynikPolecenia(0, "", "")
BRAK_USLUGI = WynikPolecenia(113, "", "Could not find service")
BLAD_5 = WynikPolecenia(5, "", "Bootstrap failed: 5: Input/output error")
BLAD_37 = WynikPolecenia(37, "", "Bootstrap failed: 37: Operation already in progress")


@dataclass
class UdawanyLaunchd(UdawanePolecenia):
    """launchctl print, bootout i bootstrap ze stanem; przerwy instalacji zapisuje `czekaj`.

    `zaladowane` to cele `domena/etykieta`. Po bootout usługa znika dopiero po `zwloka`
    odpytaniach `launchctl print`, a bootstrap w tym czasie dostaje błąd 37, jak na Macu.
    `bledy_bootstrapu` to wyniki kolejnych wywołań bootstrap przed pierwszym udanym.
    """

    przy_ekranie: bool = True
    zaladowane: set[str] = field(default_factory=set)
    zwloka: int = 0
    bledy_bootstrapu: list[WynikPolecenia] = field(default_factory=list)
    laduje: bool = True
    uid: int = 501
    przerwy: list[float] = field(default_factory=list)
    konczace: dict[str, int] = field(default_factory=dict)

    def czekaj(self, sekundy: float) -> None:
        self.przerwy.append(sekundy)

    def bootstrapy(self) -> list[list[str]]:
        return [w for w in self.wywolania if w[:2] == ["launchctl", "bootstrap"]]

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        wynik = super().uruchom(polecenie, kodowanie, limit_s, wejscie)
        if polecenie[:2] == ["launchctl", "print"]:
            return self._print(polecenie[2])
        if polecenie[:2] == ["launchctl", "bootout"]:
            return self._bootout(polecenie[2])
        if polecenie[:2] == ["launchctl", "bootstrap"]:
            return self._bootstrap(polecenie[2], Path(polecenie[3]).stem)
        return wynik

    def _print(self, cel: str) -> WynikPolecenia:
        if cel == f"gui/{self.uid}":
            return OK if self.przy_ekranie else BRAK_USLUGI
        if self.konczace.get(cel, 0) > 0:
            self.konczace[cel] -= 1
            return WynikPolecenia(0, "state = exiting\n", "")
        if cel in self.zaladowane:
            return WynikPolecenia(0, "state = running\n", "")
        return BRAK_USLUGI

    def _bootout(self, cel: str) -> WynikPolecenia:
        if cel not in self.zaladowane:
            return WynikPolecenia(3, "", "Boot-out failed: 3: No such process")
        self.zaladowane.discard(cel)
        self.konczace[cel] = self.zwloka
        return OK

    def _bootstrap(self, domena: str, etykieta: str) -> WynikPolecenia:
        if any(ile > 0 and cel.endswith("/" + etykieta) for cel, ile in self.konczace.items()):
            return BLAD_37
        if self.bledy_bootstrapu:
            return self.bledy_bootstrapu.pop(0)
        if self.laduje:
            self.zaladowane.add(f"{domena}/{etykieta}")
        return OK
