"""Odinstalowanie: automaty użytkownika wracają do stanu sprzed Pulsatora, potem usługa."""

from dataclasses import dataclass, field
from pathlib import Path

from pulsator import instalacja
from pulsator.baza import Baza
from pulsator.harmonogram.launchd import HarmonogramLaunchd
from pulsator.harmonogram.pora import BladHarmonogramu
from pulsator.harmonogram.windows import KODOWANIE_KONSOLI, HarmonogramWindows
from pulsator.napisy import napisy
from pulsator.sledzenie import kopia_crontaba
from pulsator.sledzenie_przywracanie import przywroc_crontab
from pulsator.system import Polecenia, WynikPolecenia
from pulsator.zegar import Zegar

BRAK_PROGRAMU = 127


@dataclass
class WynikPorzadkow:
    """Nazwy automatów z przywróconym wierszem i z usuniętym wpisem oraz kopia crontaba."""

    przywrocone: list[str] = field(default_factory=list)
    usuniete: list[str] = field(default_factory=list)
    kopia: Path | None = None


class BladPorzadkow(Exception):
    """Porządki się nie udały; usługa została, a `wynik` mówi, co zdążyło się zrobić."""

    def __init__(self, opis: str, wynik: WynikPorzadkow) -> None:
        super().__init__(opis)
        self.opis = opis
        self.wynik = wynik


def _nazwy(baza: Baza, identyfikatory: list[str]) -> list[str]:
    return [(a.nazwa if (a := baza.automat(i)) else i) for i in identyfikatory]


def _opis(wynik: WynikPolecenia) -> str:
    return (wynik.blad or wynik.wyjscie).strip() or f"kod {wynik.kod}"


def _oryginaly(baza: Baza) -> dict[str, str]:
    wiersze = baza.polaczenie.execute("SELECT automat_id, oryginalny_wiersz FROM sledzenie_cron")
    return {str(w["automat_id"]): str(w["oryginalny_wiersz"]) for w in wiersze}


def _crontab(polecenia: Polecenia, wynik: WynikPorzadkow) -> str | None:
    """Treść crontaba; None, gdy na komputerze nie ma programu crontab (nie ma czego cofać)."""
    odczyt = polecenia.uruchom(["crontab", "-l"])
    if odczyt.kod == 0:
        return odczyt.wyjscie
    if "no crontab" in odczyt.blad.lower():
        return ""
    if odczyt.kod == BRAK_PROGRAMU:
        return None
    raise BladPorzadkow(napisy()["odinstalowanie_blad_odczytu"].format(opis=_opis(odczyt)), wynik)


def przywroc_cron(
    baza: Baza, polecenia: Polecenia, zegar: Zegar, wynik: WynikPorzadkow
) -> WynikPorzadkow:
    """Jeden odczyt, jedna kopia, zamiana w pamięci, jeden zapis i odczyt po zapisie (S48)."""
    n = napisy()
    stary = _crontab(polecenia, wynik)
    if stary is None:
        return wynik
    oryginaly = _oryginaly(baza)
    zmiana = przywroc_crontab(stary, oryginaly)
    if zmiana.bez_oryginalu:
        nazwy = ", ".join(_nazwy(baza, zmiana.bez_oryginalu))
        raise BladPorzadkow(n["odinstalowanie_bez_oryginalu"].format(nazwy=nazwy), wynik)
    if zmiana.tresc == stary:
        return wynik
    wynik.kopia = kopia_crontaba(baza.sciezka.parent, stary, zegar)
    zapis = polecenia.uruchom(["crontab", "-"], wejscie=zmiana.tresc)
    if zapis.kod != 0:
        raise BladPorzadkow(n["odinstalowanie_blad_zapisu"].format(opis=_opis(zapis)), wynik)
    po_zapisie = przywroc_crontab(_crontab(polecenia, wynik) or "", oryginaly)
    zostaly = [
        i
        for i in po_zapisie.przywrocone + po_zapisie.usuniete
        if i in zmiana.przywrocone + zmiana.usuniete
    ]
    if zostaly:
        nazwy = ", ".join(_nazwy(baza, zostaly))
        raise BladPorzadkow(n["odinstalowanie_niepotwierdzone"].format(nazwy=nazwy), wynik)
    with baza.polaczenie:
        for automat_id in zmiana.przywrocone:
            baza.polaczenie.execute("UPDATE automat SET sledzony = 0 WHERE id = ?", (automat_id,))
            baza.polaczenie.execute(
                "DELETE FROM sledzenie_cron WHERE automat_id = ?", (automat_id,)
            )
    wynik.przywrocone += _nazwy(baza, zmiana.przywrocone)
    wynik.usuniete += _nazwy(baza, zmiana.usuniete)
    return wynik


def _automaty_pulsatora(baza: Baza) -> list[tuple[str, str]]:
    return [(a.id, a.nazwa) for a in baza.automaty() if a.zrodlo == "pulsator"]


def usun_launchd(
    kontekst: instalacja.Kontekst, polecenia: Polecenia, baza: Baza, wynik: WynikPorzadkow
) -> None:
    """Usuwa plisty automatów ze skilli z ~/Library/LaunchAgents; definicje zostają w bazie."""
    harmonogram = HarmonogramLaunchd(
        katalog=kontekst.dom / "Library" / "LaunchAgents",
        polecenia=polecenia,
        uid=kontekst.uid,
        system=kontekst.system,
    )
    for automat_id, nazwa in _automaty_pulsatora(baza):
        try:
            if not harmonogram.sciezka_plist(automat_id).exists():
                continue
            harmonogram.usun(automat_id)
        except (BladHarmonogramu, OSError) as blad:
            opis = napisy()["odinstalowanie_blad_harmonogramu"].format(nazwa=nazwa, opis=blad)
            raise BladPorzadkow(opis, wynik) from blad
        wynik.usuniete.append(nazwa)


def usun_windows(polecenia: Polecenia, baza: Baza, wynik: WynikPorzadkow) -> None:
    """Usuwa zadania \\Pulsator\\<id> automatów ze skilli; definicje zostają w bazie."""
    harmonogram = HarmonogramWindows(polecenia=polecenia, system="Windows")
    for automat_id, nazwa in _automaty_pulsatora(baza):
        try:
            zadanie = harmonogram.nazwa_zadania(automat_id)
            pytanie = ["schtasks", "/query", "/tn", zadanie]
            if polecenia.uruchom(pytanie, kodowanie=KODOWANIE_KONSOLI).kod != 0:
                continue
            harmonogram.usun(automat_id)
        except BladHarmonogramu as blad:
            opis = napisy()["odinstalowanie_blad_harmonogramu"].format(nazwa=nazwa, opis=blad)
            raise BladPorzadkow(opis, wynik) from blad
        wynik.usuniete.append(nazwa)


def uporzadkuj(
    kontekst: instalacja.Kontekst, polecenia: Polecenia, baza: Baza, zegar: Zegar
) -> WynikPorzadkow:
    """Cron (śledzone i wpisy ze skilli) jednym zapisem, potem launchd albo Harmonogram Windows."""
    wynik = WynikPorzadkow()
    if kontekst.system == "Windows":
        usun_windows(polecenia, baza, wynik)
        return wynik
    przywroc_cron(baza, polecenia, zegar, wynik)
    if kontekst.system == "Darwin":
        usun_launchd(kontekst, polecenia, baza, wynik)
    return wynik


def odinstaluj_z_porzadkami(
    kontekst: instalacja.Kontekst, polecenia: Polecenia, baza: Baza, zegar: Zegar
) -> WynikPorzadkow:
    """Usługę usuwa dopiero po porządkach; ich błąd zostawia usługę i zgłasza BladPorzadkow."""
    wynik = uporzadkuj(kontekst, polecenia, baza, zegar)
    instalacja.odinstaluj(kontekst, polecenia, baza)
    return wynik


def _lista(nazwy: list[str]) -> str:
    return f": {', '.join(nazwy)}" if nazwy else ""


def wydruk(wynik: WynikPorzadkow) -> list[str]:
    """Linie wydruku: ile wierszy przywrócono, ile wpisów usunięto, gdzie kopia crontaba."""
    n = napisy()
    linie = [
        n["odinstalowanie_przywrocone"].format(
            ile=len(wynik.przywrocone), nazwy=_lista(wynik.przywrocone)
        ),
        n["odinstalowanie_usuniete"].format(ile=len(wynik.usuniete), nazwy=_lista(wynik.usuniete)),
    ]
    if wynik.kopia is not None:
        linie.append(n["odinstalowanie_kopia"].format(sciezka=wynik.kopia))
    else:
        linie.append(n["odinstalowanie_bez_kopii"])
    return linie


def wydruk_bledu(blad: BladPorzadkow) -> list[str]:
    """Czego nie zrobiono, co zdążyło się zrobić, gdzie kopia i co zrobić ręcznie."""
    n = napisy()
    linie = [n["odinstalowanie_przerwane"].format(opis=blad.opis), *wydruk(blad.wynik)]
    if blad.wynik.kopia is not None:
        linie.append(n["odinstalowanie_kopia_reczna"].format(sciezka=blad.wynik.kopia))
    linie.append(n["odinstalowanie_reczne"])
    return linie
