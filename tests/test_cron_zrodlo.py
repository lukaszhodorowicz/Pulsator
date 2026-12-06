"""Testy źródła cron na udawanym crontabie i dzienniku (S9, S15, S18)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pulsator.model import Automat
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla import ZrodloAutomatow
from pulsator.zrodla.cron import ZrodloCron
from tests.conftest import TERAZ

WAW = ZoneInfo("Europe/Warsaw")
CRONTAB = """\
# m h dom mon dow command
SHELL=/bin/bash
MAILTO=""
PATH = /usr/bin:/bin

*/15 * * * * ~/bin/pobierz-ustawienia.sh -q
15 3 * * * cd ~/kopie && kopia.py --pelna  # Nocna kopia
30 5 * * 0 flock -n /tmp/p.lock python3 -m przeglad
0 9 1 * * pulsator uruchom cron:faktury -- ~/faktury.sh
@reboot /home/jan/bin/start-serwera
  # 0 4 * * * wylaczony.sh
61 * * * * zly-wzor.sh
"""


def journal(teraz: datetime) -> tuple[str, ...]:
    od = int((teraz - timedelta(days=7)).timestamp())
    return (
        "journalctl",
        "-t",
        "CRON",
        "-t",
        "CROND",
        "--since",
        f"@{od}",
        "-o",
        "short-iso",
        "--no-pager",
    )


DZIENNIK = """\
-- Logs begin at Sat 2026-12-05 10:00:00 CET. --
2026-12-06T11:45:01+0100 h CRON[101]: (jan) CMD (~/bin/pobierz-ustawienia.sh -q)
2026-12-06T11:45:01+0100 h CRON[102]: (root) CMD (~/bin/pobierz-ustawienia.sh -q)
2026-12-06T11:46:00+0100 h CRON[103]: pam_unix(cron:session): session closed for user jan
2026-12-06T03:15:01+0100 h CRON[104]: (jan) CMD (cd ~/kopie && kopia.py --pelna  # Nocna kopia)
2026-12-06T09:00:01+0100 h CRON[105]: (jan) CMD (pulsator uruchom cron:faktury -- ~/faktury.sh)
2026-12-06T11:30:01+0100 h CRON[106]: (jan) CMD (~/bin/pobierz-ustawienia.sh -q)
"""
OK = WynikPolecenia


def zrodlo(
    crontab: str = CRONTAB, dziennik: str | None = DZIENNIK, syslog: str | None = None
) -> tuple[ZrodloCron, UdawanePolecenia]:
    wyniki: dict[tuple[str, ...], WynikPolecenia] = {("crontab", "-l"): OK(0, crontab, "")}
    if dziennik is not None:
        wyniki[journal(TERAZ)] = OK(0, dziennik, "")
    if syslog is not None:
        wyniki[("grep", "-a", " CMD (", "/var/log/syslog")] = OK(0, syslog, "")
    p = UdawanePolecenia(wyniki)
    z = ZrodloCron(p, StalyZegar(TERAZ), strefa=WAW, maszyna="laptop", uzytkownik="jan")
    return z, p


def po_nazwie(z: ZrodloCron) -> dict[str, Automat]:
    return {a.nazwa: a for a in z.automaty()}


def test_spelnia_interfejs_zrodla() -> None:
    z: ZrodloAutomatow = zrodlo()[0]
    assert z.dostepne()


def test_S9_wpisy_crontaba_bez_komentarzy_zmiennych_i_zlych_wzorow() -> None:
    """S9: automat założony w terminalu (wiersz crontaba) jest widoczny bez rejestrowania."""
    z, p = zrodlo()
    automaty = z.automaty()
    assert [a.nazwa for a in automaty] == [
        "pobierz-ustawienia",
        "Nocna kopia",
        "przeglad",
        "faktury",
        "start-serwera",
    ]
    assert all(a.zrodlo == "cron" and a.maszyna == "laptop" for a in automaty)
    assert automaty[1].polecenie == "cd ~/kopie && kopia.py --pelna"
    assert p.wywolania[0] == ["crontab", "-l"]


def test_S9_nowy_wiersz_w_crontabie_pojawia_sie_od_razu() -> None:
    z, _ = zrodlo(crontab=CRONTAB + "0 7 * * 1-5 ~/raport.py\n")
    assert "raport" in po_nazwie(z)


def test_harmonogram_slowami_w_automacie() -> None:
    kiedy = {a.nazwa: a.harmonogram_slowami for a in zrodlo()[0].automaty()}
    assert kiedy["pobierz-ustawienia"] == "co 15 min"
    assert kiedy["Nocna kopia"] == "codziennie 03:15"
    assert kiedy["przeglad"] == "w niedziele 05:30"
    assert kiedy["faktury"] == "1. dnia miesiąca 09:00"
    assert kiedy["start-serwera"] == "przy starcie"


def test_id_jest_stale_i_rozne_dla_wierszy() -> None:
    a1 = zrodlo()[0].automaty()
    a2 = zrodlo()[0].automaty()
    assert [a.id for a in a1] == [a.id for a in a2]
    assert len({a.id for a in a1}) == len(a1)


def test_brak_crontaba_to_pusta_lista_a_brak_crona_to_niedostepne() -> None:
    p = UdawanePolecenia({("crontab", "-l"): OK(1, "", "no crontab for jan\n")})
    z = ZrodloCron(p, StalyZegar(TERAZ), strefa=WAW, maszyna="m", uzytkownik="jan")
    assert z.dostepne() and z.automaty() == []
    z = ZrodloCron(UdawanePolecenia(), StalyZegar(TERAZ), strefa=WAW, maszyna="m", uzytkownik="u")
    assert not z.dostepne() and z.automaty() == []


def test_S15_przebiegi_z_dziennika_maja_wynik_ruszyl() -> None:
    """S15: automat z crona bez śledzenia ma tylko »ruszył o« (wynik ruszyl), nie jest śledzony."""
    z, _ = zrodlo()
    a = po_nazwie(z)["pobierz-ustawienia"]
    assert not a.sledzony
    przebiegi = z.przebiegi(a, TERAZ - timedelta(days=1))
    assert [(p.start, p.wynik) for p in przebiegi] == [
        (datetime(2026, 12, 6, 11, 30, 1, tzinfo=WAW), "ruszyl"),
        (datetime(2026, 12, 6, 11, 45, 1, tzinfo=WAW), "ruszyl"),
    ]
    assert all(p.kod is None and p.koniec is None for p in przebiegi)


def test_przebieg_z_komentarzem_na_koncu_wiersza() -> None:
    z, _ = zrodlo()
    a = po_nazwie(z)["Nocna kopia"]
    (p,) = z.przebiegi(a, TERAZ - timedelta(days=1))
    assert p.start == datetime(2026, 12, 6, 3, 15, 1, tzinfo=WAW)


def test_przebiegi_od_chwili() -> None:
    z, _ = zrodlo()
    a = po_nazwie(z)["pobierz-ustawienia"]
    od = datetime(2026, 12, 6, 11, 40, tzinfo=WAW)
    assert len(z.przebiegi(a, od)) == 1


def test_nakladka_pulsatora_nie_liczona_podwojnie() -> None:
    """Wiersz z nakładką ma id z nakładki, jest śledzony, a dziennik nie daje mu przebiegów."""
    z, _ = zrodlo()
    a = po_nazwie(z)["faktury"]
    assert a.id == "cron:faktury" and a.sledzony
    assert z.przebiegi(a, TERAZ - timedelta(days=1)) == []
    wszystkie = [p for x in z.automaty() for p in z.przebiegi(x, TERAZ - timedelta(days=1))]
    assert len(wszystkie) == 3


def test_ten_sam_skrypt_o_dwoch_porach_dzieli_przebiegi_po_wzorze() -> None:
    crontab = "0 8 * * * /bin/x.sh\n30 11 * * * /bin/x.sh\n"
    dziennik = (
        "2026-12-06T08:00:01+0100 h CRON[1]: (jan) CMD (/bin/x.sh)\n"
        "2026-12-06T11:30:01+0100 h CRON[2]: (jan) CMD (/bin/x.sh)\n"
    )
    z, _ = zrodlo(crontab=crontab, dziennik=dziennik)
    rano, poludnie = z.automaty()
    od = TERAZ - timedelta(days=1)
    assert [p.start.hour for p in z.przebiegi(rano, od)] == [8]
    assert [p.start.hour for p in z.przebiegi(poludnie, od)] == [11]


def test_bez_dziennika_systemd_czyta_syslog() -> None:
    syslog = (
        "Dec  6 11:30:01 h CRON[9]: (jan) CMD (~/bin/pobierz-ustawienia.sh -q)\n"
        "2026-12-06T11:45:01.123456+01:00 h CRON[9]: (jan) CMD "
        "(~/bin/pobierz-ustawienia.sh -q)\n"
    )
    z, p = zrodlo(dziennik=None, syslog=syslog)
    a = po_nazwie(z)["pobierz-ustawienia"]
    przebiegi = z.przebiegi(a, TERAZ - timedelta(days=1))
    assert [x.start for x in przebiegi] == [
        datetime(2026, 12, 6, 11, 30, 1, tzinfo=WAW),
        datetime(2026, 12, 6, 11, 45, 1, 123456, tzinfo=WAW),
    ]
    assert ["grep", "-a", " CMD (", "/var/log/syslog"] in p.wywolania


def test_pusty_dziennik_systemd_tez_przechodzi_na_syslog() -> None:
    syslog = "Dec  6 03:15:01 h CRON[9]: (jan) CMD (flock -n /tmp/p.lock python3 -m przeglad)\n"
    z, _ = zrodlo(dziennik="-- No entries --\n", syslog=syslog)
    a = po_nazwie(z)["przeglad"]
    assert len(z.przebiegi(a, TERAZ - timedelta(days=1))) == 1


def test_bez_zadnego_dziennika_brak_przebiegow() -> None:
    z, _ = zrodlo(dziennik=None)
    a = z.automaty()[0]
    assert z.przebiegi(a, TERAZ - timedelta(days=1)) == []


def test_nastepny_i_poprzedni_termin_w_strefie_komputera() -> None:
    z, _ = zrodlo()
    a = po_nazwie(z)
    # TERAZ to 11:00 UTC = 12:00 w Warszawie
    assert z.nastepny(a["Nocna kopia"]) == datetime(2026, 12, 7, 3, 15, tzinfo=WAW)
    assert z.poprzedni(a["Nocna kopia"]) == datetime(2026, 12, 6, 3, 15, tzinfo=WAW)
    assert z.nastepny(a["pobierz-ustawienia"]) == datetime(2026, 12, 6, 12, 15, tzinfo=WAW)
    assert z.nastepny(a["start-serwera"]) is None


def test_S18_automat_ktory_nie_ruszyl_o_porze_jest_spozniony() -> None:
    """S18: niedzielna pora 05:30 minęła, a w dzienniku nie ma startu."""
    z, _ = zrodlo()
    a = po_nazwie(z)["przeglad"]
    assert z.spozniony(a)


def test_S18_automat_ktory_ruszyl_o_porze_nie_jest_spozniony() -> None:
    z, _ = zrodlo()
    a = po_nazwie(z)
    assert not z.spozniony(a["Nocna kopia"])
    assert not z.spozniony(a["pobierz-ustawienia"])


def test_S18_w_ciagu_dwoch_minut_po_porze_jeszcze_nie_spozniony() -> None:
    teraz = datetime(2026, 12, 6, 12, 0, 30, tzinfo=WAW)
    wczoraj = "2026-12-05T11:59:01+0100 h CRON[1]: (jan) CMD (/bin/y.sh)\n"
    p = UdawanePolecenia({("crontab", "-l"): OK(0, "59 11 * * * /bin/y.sh\n", "")})
    for t in (teraz, teraz + timedelta(minutes=2)):
        p.wyniki[journal(t)] = OK(0, wczoraj, "")
    z = ZrodloCron(p, StalyZegar(teraz), strefa=WAW, maszyna="m", uzytkownik="jan")
    (a,) = z.automaty()
    assert not z.spozniony(a)
    z = ZrodloCron(
        p, StalyZegar(teraz + timedelta(minutes=2)), strefa=WAW, maszyna="m", uzytkownik="jan"
    )
    assert z.spozniony(a)


def test_bez_dziennika_nie_wiadomo_czy_spozniony() -> None:
    """Mac bez dziennika crona: brak startów nie znaczy spóźnienia."""
    z, _ = zrodlo(dziennik=None)
    assert not any(z.spozniony(a) for a in z.automaty())


def test_bez_klikniecia_nic_nie_zapisuje_do_crontaba() -> None:
    z, p = zrodlo()
    for a in z.automaty():
        z.przebiegi(a, TERAZ - timedelta(days=1))
        z.nastepny(a)
        z.spozniony(a)
    assert all(w[:2] != ["crontab", "-"] and w[-1:] != ["-"] for w in p.wywolania)


def test_terminy_z_wzoru_w_oknie() -> None:
    """S6: zaplanowane przebiegi na oś doby; od włącznie, do wyłącznie."""
    z, _ = zrodlo()
    a = po_nazwie(z)["pobierz-ustawienia"]
    terminy = z.terminy(a, TERAZ, TERAZ + timedelta(hours=1))
    assert terminy == [TERAZ + timedelta(minutes=m) for m in (0, 15, 30, 45)]
    assert z.terminy(a, TERAZ + timedelta(seconds=1), TERAZ + timedelta(minutes=15)) == []
