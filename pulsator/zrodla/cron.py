"""Źródło automatów z crontaba użytkownika: wpisy, starty z dziennika crona i terminy z wzoru."""

import getpass
import hashlib
import platform
import re
import shlex
from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from pulsator.model import Automat, Przebieg
from pulsator.system import Polecenia
from pulsator.zegar import Zegar
from pulsator.zrodla.dziennik_crona import DziennikCrona, OdczytDziennika, PamiecDziennika
from pulsator.zrodla.wzor_crona import JEZYK_OPISU, BladWzoru, WzorCrona

OKNO_DZIENNIKA = timedelta(days=7)
SPOZNIENIE = timedelta(minutes=2)
ZAPAS = timedelta(minutes=5)  # kolejny odczyt zachodzi na poprzedni: późno dopisane wiersze
ZMIENNA = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\s*=")
WZOR_MAKRO = re.compile(r"^(\s*)(@\S+)(\s+)(.*)$")
WZOR_PIEC = re.compile(r"^(\s*)(\S+\s+\S+\s+\S+\s+\S+\s+\S+)(\s+)(.*)$")
KOMENTARZ = re.compile(r"\s#\s*(.*?)\s*$")
KOMENTARZ_SUFIKS = re.compile(r"\s+#\s*.*$")
NAKLADKA = re.compile(r"(?:^|[\s/])pulsator'?\s+uruchom\s+(\S+)(?:\s+--)?\s*")
SAMA_NAKLADKA = re.compile(r"(?:'[^']*/|\S*/)?pulsator'?\s+uruchom\s+\S+")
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


@dataclass(frozen=True)
class RozbityWiersz:
    """Wiersz crontaba rozbity na wzór czasu, polecenie i opcjonalny komentarz."""

    prefiks: str
    wzor: WzorCrona
    polecenie: str
    komentarz: str | None
    komentarz_sufiks: str
    id: str
    nakladka: bool
    reszta_po_nakladce: str


def czy_sama_nakladka(polecenie: str) -> bool:
    """Prawda, gdy polecenie to samo `pulsator uruchom <id>` bez oryginału po `--`."""
    return SAMA_NAKLADKA.fullmatch(polecenie.strip()) is not None


def rozbierz_wiersz_crona(wiersz: str) -> RozbityWiersz | None:
    """Rozbija pojedynczy wiersz crontaba; dla komentarzy, zmiennych i błędnych wzorów daje None."""
    czysty = wiersz.strip()
    if not czysty or czysty.startswith("#") or ZMIENNA.match(czysty):
        return None
    if czysty.startswith("@"):
        m = WZOR_MAKRO.match(wiersz)
        if not m:
            return None
        tekst_wzoru = m.group(2)
    else:
        m = WZOR_PIEC.match(wiersz)
        if not m:
            return None
        tekst_wzoru = " ".join(m.group(2).split())
    prefiks, reszta = m.group(1) + m.group(2) + m.group(3), m.group(4)
    try:
        wzor = WzorCrona.z_tekstu(tekst_wzoru)
    except BladWzoru:
        return None
    kom_m = KOMENTARZ.search(reszta)
    suf_m = KOMENTARZ_SUFIKS.search(reszta)
    polecenie = _bez_komentarza(reszta)
    if not polecenie:
        return None
    nakladka = NAKLADKA.search(polecenie)
    if nakladka:
        id_ = nakladka.group(1)
        reszta_po = polecenie[nakladka.end() :].strip()
    else:
        skrot = hashlib.sha1(f"{wzor.tekst}\n{polecenie}".encode()).hexdigest()[:12]
        id_, reszta_po = f"cron:{skrot}", ""
    komentarz = kom_m.group(1) if kom_m and kom_m.group(1) else None
    return RozbityWiersz(
        prefiks=prefiks,
        wzor=wzor,
        polecenie=polecenie,
        komentarz=komentarz,
        komentarz_sufiks=suf_m.group(0) if suf_m else "",
        id=id_,
        nakladka=bool(nakladka),
        reszta_po_nakladce=reszta_po,
    )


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
        pamiec: PamiecDziennika | None = None,
    ) -> None:
        """`pamiec` wspólna dla kolejnych obiegów sprawia, że czytają dziennik od ostatniego."""
        self.polecenia = polecenia
        self.zegar = zegar
        self.strefa = strefa
        self.maszyna = maszyna or platform.node()
        self.uzytkownik = uzytkownik or getpass.getuser()
        self._wpisy: list[_Wpis] | None = None
        self._odczyt: tuple[datetime, OdczytDziennika] | None = None
        self._starty_polecen: dict[str, list[datetime]] = {}
        self.pamiec = pamiec or PamiecDziennika()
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
            wybrane: dict[str, _Wpis] = {}  # jeden na id; dubel obok nakładki wygrywa z nią
            for x in filter(None, map(self._wpis, tekst.splitlines())):
                if (p := wybrane.get(x.automat.id)) is None or (p.nakladka and not x.nakladka):
                    wybrane[x.automat.id] = x
            self._wpisy = list(wybrane.values())
        return self._wpisy

    def _wpis(self, wiersz: str) -> _Wpis | None:
        r = rozbierz_wiersz_crona(wiersz)
        if r is None:
            return None
        if r.nakladka:
            domyslna_nazwa = (
                _nazwa_ze_skryptu(r.reszta_po_nakladce) if r.reszta_po_nakladce else r.id
            )
        else:
            domyslna_nazwa = _nazwa_ze_skryptu(r.polecenie)
        automat = Automat(
            id=r.id,
            maszyna=self.maszyna,
            zrodlo="cron",
            nazwa=r.komentarz or domyslna_nazwa,
            polecenie=r.polecenie,
            harmonogram_slowami=r.wzor.slowami(JEZYK_OPISU),
            sledzony=r.nakladka,
        )
        return _Wpis(automat, r.wzor, r.nakladka)

    def automat_z_wiersza(self, wiersz: str) -> Automat | None:
        """Automat, którym byłby ten wiersz crontaba (to samo id co przy odczycie)."""
        wpis = self._wpis(wiersz)
        return wpis.automat if wpis else None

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
        starty = self._starty_polecenia(od, polecenie)
        return [
            Przebieg(automat_id=automat.id, start=start, wynik="ruszyl")
            for start in starty[bisect_left(starty, od) :]
            if wzor is None or wzor.pasuje(start, self.strefa)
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
        """Odczyt dziennika od `od` (najmniej 7 dni wstecz), jeden na obieg dla wszystkich wpisów.

        Gdy wspólna pamięć sięga `od`, czytam tylko wiersze od jej ostatniego odczytu (z zapasem).
        """
        if self._odczyt is None or self._odczyt[0] > od:
            teraz, p = self.zegar.teraz(), self.pamiec
            if p.obejmuje_od(od) and p.do is not None:
                granica = p.do - ZAPAS
                p.dobierz(self._dziennik.odczyt(granica), granica, teraz)
            else:
                od = min(od, teraz - OKNO_DZIENNIKA)
                p.zastap(self._dziennik.odczyt(od), od, teraz)
            self._odczyt = (p.od or od, p.odczyt)
            self._starty_polecen = {}
            czyste: dict[str, str] = {}
            for start, cmd in p.odczyt.starty:
                if cmd not in czyste:
                    czyste[cmd] = _bez_komentarza(cmd)
                    self._starty_polecen.setdefault(czyste[cmd], [])
                self._starty_polecen[czyste[cmd]].append(start)
        return self._odczyt[1]

    def chwila_odczytu(self) -> datetime | None:
        """Chwila ostatniego udanego odczytu dziennika; None, gdy w tym obiegu go nie było."""
        return self.pamiec.do if self._odczyt is not None else None

    def _starty_polecenia(self, od: datetime, polecenie: str) -> list[datetime]:
        """Posortowane starty jednego polecenia z odczytu dziennika."""
        self._starty_od(od)
        return self._starty_polecen.get(polecenie, [])


def cron_na_obiegi(polecenia: Polecenia, zegar: Zegar) -> Callable[[], ZrodloCron]:
    """Źródło crona na każdy obieg od nowa (świeży crontab) ze wspólną pamięcią dziennika:
    pierwszy obieg czyta całą historię raz, kolejne tylko wiersze po poprzednim odczycie."""
    pamiec = PamiecDziennika()
    return lambda: ZrodloCron(polecenia, zegar, pamiec=pamiec)
