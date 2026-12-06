"""Starty crona z dziennika (journal i syslog razem) wraz z chwilą, od której dziennik sięga."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo

from pulsator.system import Polecenia
from pulsator.zegar import Zegar

SYSLOGI = ("/var/log/syslog.1", "/var/log/syslog")
WIERSZ_CMD = re.compile(r"\((?P<u>[^)]+)\)\s+CMD\s+\((?P<cmd>.*)\)\s*$")
CZAS_ISO = re.compile(r"^(\d{4}-\d\d-\d\dT\S+)\s")
CZAS_SYSLOG = re.compile(r"^([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d\d):(\d\d):(\d\d)\s")
MIESIACE = [str(x) for x in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()]
# Po identyfikatorze, nie po -u cron: journald gubi jednostkę części krótkich procesów CRON.
JOURNAL = ["journalctl", "-t", "CRON", "-t", "CROND"]
WYDRUK = ["-o", "short-iso", "--no-pager"]
PAMIEC_WSTECZ = timedelta(days=31)  # zbieracz trzyma 30 dni historii


@dataclass
class OdczytDziennika:
    """Starty użytkownika (czas, polecenie) i początek dziennika; None = nie wiadomo, od kiedy."""

    starty: list[tuple[datetime, str]] = field(default_factory=list)
    poczatek: datetime | None = None

    def obejmuje(self, chwila: datetime) -> bool:
        """Dziennik sięga do `chwila`, więc brak startu po niej coś znaczy."""
        return self.poczatek is not None and self.poczatek <= chwila


@dataclass
class PamiecDziennika:
    """Odczyt dziennika trzymany między obiegami: `od` = skąd sięga, `do` = kiedy go zrobiono."""

    od: datetime | None = None
    do: datetime | None = None
    odczyt: OdczytDziennika = field(default_factory=OdczytDziennika)

    def obejmuje_od(self, chwila: datetime) -> bool:
        """Pamięć ma starty od `chwila`, więc wystarczy dobrać wiersze po ostatnim odczycie."""
        return self.od is not None and self.do is not None and self.od <= chwila

    def dobierz(self, nowy: OdczytDziennika, od: datetime, do: datetime) -> None:
        """Starty sprzed `od` zostają z pamięci, od `od` biorę z nowego odczytu; `do` = teraz.

        Pusty odczyt (dziennik nie odpowiedział) niczego nie zmienia: następny obieg czyta
        znów od poprzedniego udanego. Starsze niż PAMIEC_WSTECZ starty wypadają z pamięci.
        """
        if (nowy.poczatek is None and not nowy.starty) or self.od is None:
            return
        obciete = max(self.od, do - PAMIEC_WSTECZ)
        stare = [s for s in self.odczyt.starty if obciete <= s[0] < od]
        poczatki = [x for x in (self.odczyt.poczatek, nowy.poczatek) if x is not None]
        poczatek = max(min(poczatki), obciete) if poczatki else None
        self.odczyt = OdczytDziennika(stare + nowy.starty, poczatek)
        self.od, self.do = obciete, do

    def zastap(self, odczyt: OdczytDziennika, od: datetime, do: datetime) -> None:
        """Pełny odczyt od `od`; pusty zostawia pamięć bez odczytu (następny obieg czyta całość)."""
        udany = odczyt.poczatek is not None or bool(odczyt.starty)
        self.odczyt, self.od, self.do = odczyt, od, do if udany else None


class DziennikCrona:
    """Czyta journal crona, a to, czego journal nie sięga, dobiera z sysloga (z rotowanym)."""

    def __init__(self, polecenia: Polecenia, zegar: Zegar, strefa: tzinfo | None, uzytkownik: str):
        self.polecenia = polecenia
        self.zegar = zegar
        self.strefa = strefa
        self.uzytkownik = uzytkownik
        self._czasy: dict[str, datetime | None] = {}

    def odczyt(self, od: datetime) -> OdczytDziennika:
        """Starty od `od`: z journala, a sprzed jego początku z sysloga, bez podwójnych wierszy."""
        starty, poczatek = self._z_journala(od)
        if poczatek is None or poczatek > od:
            s_starty, s_poczatek = self._z_sysloga(od)
            granica = poczatek
            starty += [(t, c) for t, c in s_starty if granica is None or t < granica]
            poczatek = min((x for x in (poczatek, s_poczatek) if x is not None), default=None)
        return OdczytDziennika(sorted(starty), poczatek)

    def _z_journala(self, od: datetime) -> tuple[list[tuple[datetime, str]], datetime | None]:
        w = self.polecenia.uruchom([*JOURNAL, "--since", f"@{int(od.timestamp())}", *WYDRUK])
        if w.kod != 0:
            return [], None
        wiersze = [(t, x) for x in w.wyjscie.splitlines() if (t := self._czas(x))]
        poczatek = min((t for t, _ in wiersze), default=None)
        if poczatek is None or poczatek > od:
            # Pierwszy wiersz po `od` przyszedł później: sprawdź, czy journal ma coś starszego.
            starsze = [*JOURNAL, "--until", f"@{int(od.timestamp())}", "-n", "1", *WYDRUK]
            w2 = self.polecenia.uruchom(starsze)
            # Liczy się tylko wiersz naprawdę sprzed `od`: journalctl z -n potrafi pominąć --until.
            czasy2 = [t for x in w2.wyjscie.splitlines() if (t := self._czas(x))]
            if w2.kod == 0 and any(t <= od for t in czasy2):
                poczatek = od
        return self._starty(wiersze, od), poczatek

    def _z_sysloga(self, od: datetime) -> tuple[list[tuple[datetime, str]], datetime | None]:
        """Wiersze CMD z sysloga; początek to najstarszy wiersz CMD dowolnego użytkownika."""
        starty: list[tuple[datetime, str]] = []
        poczatek: datetime | None = None
        for plik in SYSLOGI:
            w = self.polecenia.uruchom(["grep", "-a", " CMD (", plik])
            if w.kod not in (0, 1):
                continue
            wiersze = [
                (t, x)
                for x in w.wyjscie.splitlines()
                if WIERSZ_CMD.search(x) and (t := self._czas(x))
            ]
            if wiersze:
                poczatek = min([*(t for t, _ in wiersze), *([poczatek] if poczatek else [])])
            starty += self._starty(wiersze, od)
        return starty, poczatek

    def _starty(
        self, wiersze: list[tuple[datetime, str]], od: datetime
    ) -> list[tuple[datetime, str]]:
        """Starty użytkownika od `od` z wierszy z już odczytanym czasem."""
        wynik = []
        for t, wiersz in wiersze:
            if t >= od and " CMD (" in wiersz and (m := WIERSZ_CMD.search(wiersz)):
                if m.group("u") == self.uzytkownik:
                    wynik.append((t, m.group("cmd")))
        return wynik

    def _czas(self, wiersz: str) -> datetime | None:
        """Czas z wiersza dziennika: ISO ze strefą albo syslog bez roku w strefie komputera."""
        if m := CZAS_ISO.match(wiersz):
            return self._czas_iso(m.group(1))
        if (m := CZAS_SYSLOG.match(wiersz)) and m.group(1) in MIESIACE:
            teraz = self.zegar.teraz().astimezone(self.strefa)
            dzien, g, mi, s = (int(x) for x in m.groups()[1:])
            t = datetime(teraz.year, MIESIACE.index(m.group(1)) + 1, dzien, g, mi, s)
            if self._strefowo(t) > teraz + timedelta(days=1):
                t = t.replace(year=t.year - 1)
            return self._strefowo(t)
        return None

    def _czas_iso(self, tekst: str) -> datetime | None:
        """Czas ISO; ten sam znacznik (starty kilku wpisów w jednej sekundzie) liczę raz."""
        if tekst not in self._czasy:
            try:
                t = datetime.fromisoformat(tekst)
                self._czasy[tekst] = t if t.tzinfo else self._strefowo(t)
            except ValueError:
                self._czasy[tekst] = None
        return self._czasy[tekst]

    def _strefowo(self, t: datetime) -> datetime:
        return t.replace(tzinfo=self.strefa) if self.strefa else t.astimezone()
