"""Testy źródła Harmonogramu zadań Windows na udawanych wydrukach `schtasks` (EN i PL)."""

from datetime import UTC, datetime, timedelta

import pytest

from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zrodla import ZrodloAutomatow
from pulsator.zrodla.harmonogram_windows import SCHTASKS, ZrodloHarmonogramWindows

NAGLOWEK_EN = (
    '"HostName","TaskName","Next Run Time","Status","Logon Mode","Last Run Time","Last Result",'
    '"Author","Task To Run","Start In","Comment","Scheduled Task State","Idle Time",'
    '"Power Management","Run As User","Delete Task If Not Rescheduled",'
    '"Stop Task If Runs X Hours and X Mins","Schedule","Schedule Type","Start Time","Start Date",'
    '"End Date","Days","Months","Repeat: Every","Repeat: Until: Time","Repeat: Until: Duration",'
    '"Repeat: Stop If Still Running"'
)
NAGLOWEK_PL = (
    '"Nazwa hosta","Nazwa zadania","Czas następnego uruchomienia","Stan","Tryb logowania",'
    '"Czas ostatniego uruchomienia","Ostatni wynik","Autor","Zadanie do uruchomienia",'
    '"Rozpocznij w","Komentarz","Stan zaplanowanego zadania","Czas bezczynności",'
    '"Zarządzanie energią","Uruchom jako użytkownik","Usuń zadanie, jeśli nie zaplanowano",'
    '"Zatrzymaj zadanie po X godz. i X min","Harmonogram","Typ harmonogramu",'
    '"Godzina rozpoczęcia","Data rozpoczęcia","Data zakończenia","Dni","Miesiące",'
    '"Powtarzaj: co","Powtarzaj: do: godzina","Powtarzaj: do: czas trwania",'
    '"Powtarzaj: zatrzymaj, jeśli nadal działa"'
)


def wiersz(
    nazwa: str,
    nastepny: str,
    ostatni: str,
    wynik: str,
    autor: str,
    polecenie: str,
    stan: str = "Enabled",
    jako: str = "jan",
    typ: str = "Daily",
    godzina: str = "8:00:00 AM",
) -> str:
    pola = ["PC", nazwa, nastepny, "Ready", "Interactive only", ostatni, wynik, autor, polecenie]
    pola += ["N/A", "N/A", stan, "Disabled", "", jako, "Disabled", "72:00:00", "Scheduling data"]
    pola += [typ, godzina, "12/1/2026", "N/A", "Every 1 day(s)", "N/A", "Disabled", "", "", ""]
    return ",".join(f'"{p}"' for p in pola)


def wydruk_en(ostatni: str = "12/6/2026 8:00:01 AM", wynik: str = "0") -> str:
    return "\r\n".join(
        [
            "",
            NAGLOWEK_EN,
            wiersz("\\Raport", "12/7/2026 8:00:00 AM", ostatni, wynik, "PC\\jan", "C:\\r.bat"),
            wiersz("\\Kopia", "N/A", "12/5/2026 10:30:00 PM", "1", "Inny", "kopia.exe", "Disabled"),
            wiersz("\\Cudze", "12/7/2026 1:00:00 AM", "N/A", "0", "Admin", "x.exe", jako="SYSTEM"),
            wiersz("\\Microsoft\\Windows\\Defrag", "N/A", "N/A", "0", "jan", "defrag.exe"),
            NAGLOWEK_EN,
            wiersz("\\Folder\\Nowe", "N/A", "11/30/1999 12:00:00 AM", "267011", "jan", "n.exe"),
        ]
    )


def wydruk_pl() -> str:
    return "\r\n".join(
        [
            NAGLOWEK_PL,
            wiersz(
                "\\Raport",
                "07.12.2026 08:00:00",
                "06.12.2026 08:00:01",
                "-2147020576",
                "PC\\Żaneta",
                "C:\\raport.bat",
                stan="Włączone",
                jako="Żaneta",
                typ="Codziennie",
                godzina="08:00:00",
            ),
            wiersz(
                "\\Wstrzymane",
                "Nie dotyczy",
                "05.12.2026 22:30:00",
                "0",
                "PC\\Żaneta",
                "w.exe",
                stan="Wyłączone",
                jako="Żaneta",
            ),
            wiersz("\\Obce", "Nie dotyczy", "Nie dotyczy", "0", "Admin", "o.exe", jako="SYSTEM"),
        ]
    )


def zrodlo(wyjscie: str, uzytkownik: str = "jan") -> ZrodloHarmonogramWindows:
    polecenia = UdawanePolecenia({tuple(SCHTASKS): WynikPolecenia(0, wyjscie, "")})
    return ZrodloHarmonogramWindows(
        polecenia, "PC", uzytkownik=uzytkownik, strefa=UTC, system="Windows"
    )


def test_tylko_zadania_uzytkownika_bez_folderu_microsoft() -> None:
    """S9, S10: zadanie założone przez użytkownika jest widoczne, zadania systemu i cudze nie."""
    z: ZrodloAutomatow = zrodlo(wydruk_en())
    nazwy = [a.nazwa for a in z.automaty()]
    assert nazwy == ["\\Raport", "\\Kopia", "\\Folder\\Nowe"]


def test_pola_automatu_po_angielsku() -> None:
    z = zrodlo(wydruk_en())
    raport, kopia, _ = z.automaty()
    assert raport.zrodlo == "harmonogram"
    assert raport.maszyna == "PC"
    assert raport.polecenie == "C:\\r.bat"
    assert raport.harmonogram_slowami == "Daily 8:00:00 AM"
    assert not raport.wstrzymany
    assert kopia.wstrzymany
    assert z.nastepny(raport) == datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
    assert z.nastepny(kopia) is None


def test_ostatni_wynik_udany_i_blad_z_kodem() -> None:
    z = zrodlo(wydruk_en())
    raport, kopia, nowe = z.automaty()
    od = datetime(2026, 12, 1, tzinfo=UTC)
    (p,) = z.przebiegi(raport, od)
    assert (p.start, p.wynik, p.kod) == (datetime(2026, 12, 6, 8, 0, 1, tzinfo=UTC), "udany", 0)
    (b,) = z.przebiegi(kopia, od)
    assert (b.start, b.wynik, b.kod) == (datetime(2026, 12, 5, 22, 30, tzinfo=UTC), "blad", 1)
    assert z.przebiegi(nowe, od) == []


def test_wydruk_po_polsku() -> None:
    """Nagłówki i wartości po polsku: kolumny czytane po pozycji, daty dd.mm.rrrr, Wyłączone."""
    z = zrodlo(wydruk_pl(), uzytkownik="PC\\żaneta")
    raport, wstrzymane = z.automaty()
    assert raport.nazwa == "\\Raport"
    assert raport.harmonogram_slowami == "Codziennie 08:00:00"
    assert not raport.wstrzymany and wstrzymane.wstrzymany
    assert z.nastepny(raport) == datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
    assert z.nastepny(wstrzymane) is None
    (p,) = z.przebiegi(raport, datetime(2026, 12, 1, tzinfo=UTC))
    assert (p.wynik, p.kod) == ("blad", -2147020576)


def test_zmiana_last_run_time_daje_nowy_przebieg() -> None:
    polecenia = UdawanePolecenia({tuple(SCHTASKS): WynikPolecenia(0, wydruk_en(), "")})
    z = ZrodloHarmonogramWindows(polecenia, "PC", uzytkownik="jan", strefa=UTC, system="Windows")
    raport = z.automaty()[0]
    z.automaty()
    od = datetime(2026, 12, 1, tzinfo=UTC)
    assert len(z.przebiegi(raport, od)) == 1, "ten sam Last Run Time nie dubluje przebiegu"
    polecenia.wyniki[tuple(SCHTASKS)] = WynikPolecenia(
        0, wydruk_en("12/7/2026 8:00:02 AM", "267009"), ""
    )
    z.automaty()
    stary, nowy = z.przebiegi(raport, od)
    assert stary.wynik == "udany"
    assert (nowy.start, nowy.wynik) == (datetime(2026, 12, 7, 8, 0, 2, tzinfo=UTC), "ruszyl")
    polecenia.wyniki[tuple(SCHTASKS)] = WynikPolecenia(
        0, wydruk_en("12/7/2026 8:00:02 AM", "2"), ""
    )
    z.automaty()
    _, nowy = z.przebiegi(raport, od)
    assert (nowy.wynik, nowy.kod) == ("blad", 2), "koniec przebiegu uzupełnia ten sam przebieg"
    assert z.przebiegi(raport, datetime(2026, 12, 7, tzinfo=UTC)) == [nowy]


def test_uzytkownik_z_whoami_i_kodowanie_konsoli() -> None:
    wywolania: list[tuple[list[str], str | None]] = []

    class Szpieg(UdawanePolecenia):
        def uruchom(
            self,
            polecenie: list[str],
            kodowanie: str | None = None,
            limit_s: float | None = None,
            wejscie: str | None = None,
        ) -> WynikPolecenia:
            wywolania.append((list(polecenie), kodowanie))
            return super().uruchom(polecenie, kodowanie, limit_s, wejscie)

    polecenia = Szpieg(
        {
            tuple(SCHTASKS): WynikPolecenia(0, wydruk_en(), ""),
            ("whoami",): WynikPolecenia(0, "pc\\jan\r\n", ""),
        }
    )
    z = ZrodloHarmonogramWindows(polecenia, "PC", strefa=UTC, system="Windows")
    assert len(z.automaty()) == 3
    assert all(k == "oem" for _, k in wywolania), "wydruk konsoli w stronie kodowej OEM"


def test_blad_schtasks_daje_pusta_liste() -> None:
    polecenia = UdawanePolecenia({tuple(SCHTASKS): WynikPolecenia(1, "", "ERROR")})
    z = ZrodloHarmonogramWindows(polecenia, "PC", uzytkownik="u", strefa=UTC, system="Windows")
    assert z.automaty() == []
    a = zrodlo(wydruk_en()).automaty()[0]
    assert z.przebiegi(a, datetime(2026, 1, 1, tzinfo=UTC)) == []


@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_niedostepne_poza_windowsem(system: str) -> None:
    polecenia = UdawanePolecenia()
    z = ZrodloHarmonogramWindows(polecenia, "PC", uzytkownik="u", system=system)
    assert not z.dostepne()
    assert polecenia.wywolania == []
    assert ZrodloHarmonogramWindows(polecenia, "PC", uzytkownik="u", system="Windows").dostepne()


def test_czas_lokalny_bez_strefy_daje_chwile_ze_strefa() -> None:
    polecenia = UdawanePolecenia({tuple(SCHTASKS): WynikPolecenia(0, wydruk_en(), "")})
    z = ZrodloHarmonogramWindows(polecenia, "PC", uzytkownik="jan", system="Windows")
    nastepny = z.nastepny(z.automaty()[0])
    assert nastepny is not None and nastepny.utcoffset() is not None
    assert abs(nastepny - datetime(2026, 12, 7, 8, 0, tzinfo=UTC)) <= timedelta(hours=14)
