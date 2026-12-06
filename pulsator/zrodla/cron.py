"""Źródło automatów z crontaba użytkownika: wpisy, starty z dziennika crona i terminy z wzoru."""

import getpass
import hashlib
import platform
import re
import shlex
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from pulsator.model import Automat, Przebieg
from pulsator.system import Polecenia
from pulsator.zegar import Zegar
from pulsator.zrodla.dziennik_crona import DziennikCrona, OdczytDziennika
from pulsator.zrodla.wzor_crona import BladWzoru, WzorCrona

OKNO_DZIENNIKA = timedelta(days=7)
SPOZNIENIE = timedelta(minutes=2)
ZMIENNA = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\s*=")
KOMENTARZ = re.compile(r"\s#\s*(.*?)\s*$")
NAKLADKA = re.compile(r"(?:^|[\s/])pulsator\s+uruchom\s+(\S+)(?:\s+--)?\s*")
ROZSZERZENIA = {"py", "sh", "bash", "zsh", "js", "mjs", "ts", "rb", "pl", "php"}
POMIJANE = {
    "cd", "env", "nice", "ionice", "nohup", "flock", "timeout", "exec", "sudo", "time",
    "bash", "sh", "zsh", "python", "python3", "node", "uv", "run", "source", ".",
}  # fmt: skip
LACZNIKI = {"&&", "||", ";", "|", "&"}


def _bez_komentarza(polecenie: str) -> str:
    return (
        KOMENTARZ.sub("", polecenie).strip() if KOMENTARZ.search(polecenie) else polecenie.strip()
    )


def _nazwa_ze_skryptu(polecenie: str) -> str:
    """Nazwa skryptu z polecenia: plik z rozszerzeniem, inaczej pierwszy program poza nakładkami."""
    try:
        slowa = shlex.split(polecenie)
    except ValueError:
        slowa = polecenie.split()
    kandydaci: list[str] = []
    poprzednie = ""
    for slowo in slowa:
        slowo = slowo.rstrip(";")
        pomin = poprzednie in ("cd", "-n", "-w", "-u", "-c") or slowo in LACZNIKI
        poprzednie = slowo
        if pomin or slowo.startswith(("-", ">", "<", "2>", "1>")) or slowo.isdigit():
            continue
        if ZMIENNA.match(slowo):
            continue
        baza = slowo.rstrip("/").rsplit("/", 1)[-1]
        rdzen, kropka, rozszerzenie = baza.rpartition(".")
        if kropka and rdzen and rozszerzenie in ROZSZERZENIA:
            return rdzen
        if baza and not re.fullmatch(r"python3(\.\d+)?|.*\.lock", baza) and baza not in POMIJANE:
            kandydaci.append(baza)
    return kandydaci[0] if kandydaci else polecenie[:40]


@dataclass
class _Wpis:
    automat: Automat
    wzor: WzorCrona
    nakladka: bool


class ZrodloCron:
    """ZrodloAutomatow dla crona użytkownika na Linuksie i Macu; tylko czyta system."""

    def __init__(
        self,
        polecenia: Polecenia,
        zegar: Zegar,
        strefa: tzinfo | None = None,
        maszyna: str | None = None,
        uzytkownik: str | None = None,
    ) -> None:
        self.polecenia = polecenia
        self.zegar = zegar
        self.strefa = strefa
        self.maszyna = maszyna or platform.node()
        self.uzytkownik = uzytkownik or getpass.getuser()
        self._wpisy: list[_Wpis] | None = None
        self._odczyt: tuple[datetime, OdczytDziennika] | None = None
        self._dziennik = DziennikCrona(polecenia, zegar, strefa, self.uzytkownik)

    def dostepne(self) -> bool:
        w = self.polecenia.uruchom(["crontab", "-l"])
        return w.kod == 0 or "no crontab" in w.blad.lower()

    def automaty(self) -> list[Automat]:
        return [w.automat for w in self._lista_wpisow()]

    def _lista_wpisow(self) -> list[_Wpis]:
        if self._wpisy is None:
            w = self.polecenia.uruchom(["crontab", "-l"])
            tekst = w.wyjscie if w.kod == 0 else ""
            self._wpisy = [x for x in map(self._wpis, tekst.splitlines()) if x]
        return self._wpisy

    def _wpis(self, wiersz: str) -> _Wpis | None:
        wiersz = wiersz.strip()
        if not wiersz or wiersz.startswith("#") or ZMIENNA.match(wiersz):
            return None
        if wiersz.startswith("@"):
            czesci = wiersz.split(None, 1)
            tekst_wzoru, reszta = czesci[0], czesci[1] if len(czesci) > 1 else ""
        else:
            czesci = wiersz.split(None, 5)
            if len(czesci) < 6:
                return None
            tekst_wzoru, reszta = " ".join(czesci[:5]), czesci[5]
        try:
            wzor = WzorCrona.z_tekstu(tekst_wzoru)
        except BladWzoru:
            return None
        komentarz = KOMENTARZ.search(reszta)
        polecenie = _bez_komentarza(reszta)
        nakladka = NAKLADKA.search(polecenie)
        if nakladka:
            id_ = nakladka.group(1)
            nazwa_z = polecenie[nakladka.end() :] or polecenie
        else:
            skrot = hashlib.sha1(f"{wzor.tekst}\n{polecenie}".encode()).hexdigest()[:12]
            id_, nazwa_z = f"cron:{skrot}", polecenie
        nazwa = komentarz.group(1) if komentarz and komentarz.group(1) else None
        automat = Automat(
            id=id_,
            maszyna=self.maszyna,
            zrodlo="cron",
            nazwa=nazwa or _nazwa_ze_skryptu(nazwa_z),
            polecenie=polecenie,
            harmonogram_slowami=wzor.slowami(),
            sledzony=bool(nakladka),
        )
        return _Wpis(automat, wzor, bool(nakladka))

    def _wpis_automatu(self, automat: Automat) -> _Wpis | None:
        return next((w for w in self._lista_wpisow() if w.automat.id == automat.id), None)

    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]:
        """Starty z dziennika jako wynik »ruszyl«; wpis z nakładką zapisuje swoje przebiegi sam."""
        wpis = self._wpis_automatu(automat)
        if wpis and wpis.nakladka:
            return []
        polecenie = _bez_komentarza(automat.polecenie)
        blizniacze = [
            w for w in self._lista_wpisow() if not w.nakladka and w.automat.polecenie == polecenie
        ]
        wzor = wpis.wzor if wpis and len(blizniacze) > 1 else None
        return [
            Przebieg(automat_id=automat.id, start=start, wynik="ruszyl")
            for start, cmd in self._starty_od(od).starty
            if start >= od
            and _bez_komentarza(cmd) == polecenie
            and (wzor is None or wzor.pasuje(start, self.strefa))
        ]

    def nastepny(self, automat: Automat) -> datetime | None:
        wpis = self._wpis_automatu(automat)
        return wpis.wzor.nastepny(self.zegar.teraz(), self.strefa) if wpis else None

    def terminy(self, automat: Automat, od: datetime, do: datetime) -> list[datetime]:
        """Terminy z wzoru w oknie od..do (od włącznie, do wyłącznie)."""
        wpis = self._wpis_automatu(automat)
        wynik: list[datetime] = []
        if not wpis:
            return wynik
        t = wpis.wzor.nastepny(od - timedelta(minutes=1), self.strefa)
        while t is not None and t < do:
            if t >= od:
                wynik.append(t)
            t = wpis.wzor.nastepny(t, self.strefa)
        return wynik

    def poprzedni(self, automat: Automat) -> datetime | None:
        """Ostatni termin z wzoru nie później niż teraz."""
        wpis = self._wpis_automatu(automat)
        return wpis.wzor.poprzedni(self.zegar.teraz(), self.strefa) if wpis else None

    def spozniony(self, automat: Automat) -> bool:
        """Pora minęła ponad 2 minuty temu, dziennik do niej sięga, a startu od niej nie ma."""
        wpis = self._wpis_automatu(automat)
        teraz = self.zegar.teraz()
        if not wpis or wpis.nakladka:
            return False
        pora = wpis.wzor.poprzedni(teraz - SPOZNIENIE, self.strefa)
        if pora is None or not self._starty_od(pora).obejmuje(pora):
            return False  # dziennik nie sięga pory: nie wiadomo, czy ruszył
        return not self.przebiegi(automat, pora)

    def _starty_od(self, od: datetime) -> OdczytDziennika:
        """Odczyt dziennika od `od` (najmniej 7 dni wstecz); jeden odczyt służy późniejszym `od`."""
        if self._odczyt is None or self._odczyt[0] > od:
            od = min(od, self.zegar.teraz() - OKNO_DZIENNIKA)
            self._odczyt = (od, self._dziennik.odczyt(od))
        return self._odczyt[1]
