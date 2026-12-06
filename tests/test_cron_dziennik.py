"""Testy dziennika crona krótszego niż pora z harmonogramu: journal razem z syslogiem (S15, S18)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron

WAW = ZoneInfo("Europe/Warsaw")
TERAZ = datetime(2026, 12, 6, 12, 0, tzinfo=WAW)  # niedziela
OK = WynikPolecenia
CRONTAB = "0 11 * * 1-5 /opt/sklep/push.sh\n5 * * * * /bin/co-godzine.sh\n"
JOURNAL = ["journalctl", "-t", "CRON", "-t", "CROND"]
WYDRUK = ["-o", "short-iso", "--no-pager"]


def od_okna(teraz: datetime = TERAZ) -> int:
    return int((teraz - timedelta(days=7)).timestamp())


def cmd(t: datetime, polecenie: str, uzytkownik: str = "jan") -> str:
    return f"{t.isoformat()} h CRON[1]: ({uzytkownik}) CMD ({polecenie})\n"


def zrodlo(
    journal: str | None, syslog1: str | None = None, starsze: str | None = None
) -> tuple[ZrodloCron, UdawanePolecenia]:
    wyniki: dict[tuple[str, ...], WynikPolecenia] = {("crontab", "-l"): OK(0, CRONTAB, "")}
    if journal is not None:
        wyniki[(*JOURNAL, "--since", f"@{od_okna()}", *WYDRUK)] = OK(0, journal, "")
    if starsze is not None:
        klucz = (*JOURNAL, "--until", f"@{od_okna()}", "-n", "1", *WYDRUK)
        wyniki[klucz] = OK(0, starsze, "")
    if syslog1 is not None:
        wyniki[("grep", "-a", " CMD (", "/var/log/syslog.1")] = OK(0, syslog1, "")
    wyniki[("grep", "-a", " CMD (", "/var/log/syslog")] = OK(1, "", "")
    p = UdawanePolecenia(wyniki)
    z = ZrodloCron(p, StalyZegar(TERAZ), strefa=WAW, maszyna="m", uzytkownik="jan")
    return z, p


POCZATEK_JOURNALA = datetime(2026, 12, 5, 19, 58, tzinfo=WAW)
JOURNAL_OD_SOBOTY = (
    f"{POCZATEK_JOURNALA.isoformat()} h systemd[1]: Started cron.service.\n"
    + "".join(
        cmd(datetime(2026, 12, 5, 20, 5, tzinfo=WAW) + timedelta(hours=h), "/bin/co-godzine.sh")
        for h in range(16)
    )
)
PIATEK_11 = datetime(2026, 12, 4, 11, 0, 1, tzinfo=WAW)


def test_S18_journal_krotszy_niz_pora_a_start_w_syslogu_nie_jest_spoznieniem() -> None:
    """S18: piątkowy start 11:00 jest tylko w rotowanym syslogu, journal zaczyna się w sobotę."""
    syslog1 = cmd(datetime(2026, 12, 1, 8, 0, tzinfo=WAW), "/x.sh", "root") + cmd(
        PIATEK_11, "/opt/sklep/push.sh"
    )
    z, _ = zrodlo(JOURNAL_OD_SOBOTY, syslog1)
    (push, _godz) = z.automaty()
    assert not z.spozniony(push)
    starty = [p.start for p in z.przebiegi(push, TERAZ - timedelta(days=3))]
    assert starty == [PIATEK_11]


def test_S18_dziennik_nie_siega_pory_to_nie_wiadomo_a_nie_spozniony() -> None:
    """S18: bez wpisów sprzed początku journala brak startu nie znaczy spóźnienia."""
    z, _ = zrodlo(JOURNAL_OD_SOBOTY)
    (push, _godz) = z.automaty()
    assert not z.spozniony(push)


def test_S18_journal_starszy_niz_okno_daje_spoznienie_mimo_poznego_pierwszego_wiersza() -> None:
    """S18: journal ma wpisy sprzed okna, więc brak piątkowego startu to spóźnienie."""
    starsze = cmd(datetime(2026, 11, 20, 8, 0, tzinfo=WAW), "/x.sh", "root")
    z, _ = zrodlo(JOURNAL_OD_SOBOTY, starsze=starsze)
    (push, _godz) = z.automaty()
    assert z.spozniony(push)


def test_S18_journal_ignorujacy_until_nie_udaje_starszej_historii() -> None:
    """S18: journalctl --until -n 1 zwraca wiersz późniejszy niż granica; to nie dowód historii."""
    z, _ = zrodlo(JOURNAL_OD_SOBOTY, starsze=JOURNAL_OD_SOBOTY.splitlines()[0] + "\n")
    (push, _godz) = z.automaty()
    assert not z.spozniony(push)


def test_S18_syslog_siegajacy_pory_bez_startu_daje_spoznienie() -> None:
    syslog1 = cmd(datetime(2026, 12, 1, 8, 0, tzinfo=WAW), "/x.sh", "root")
    z, _ = zrodlo(JOURNAL_OD_SOBOTY, syslog1)
    (push, _godz) = z.automaty()
    assert z.spozniony(push)


def test_S15_przebiegi_doby_sklejone_z_sysloga_i_journala_bez_podwojnych() -> None:
    """S15: wpis co godzinę ma 24 przebiegi z doby, choć journal obejmuje tylko 16 z nich."""
    od = TERAZ - timedelta(days=1)
    pelne = [od + timedelta(minutes=5, seconds=1, hours=h) for h in range(24)]
    syslog1 = "".join(cmd(t, "/bin/co-godzine.sh") for t in pelne)  # zachodzi na journal
    journal = "".join(cmd(t, "/bin/co-godzine.sh") for t in pelne if t > POCZATEK_JOURNALA)
    journal = f"{POCZATEK_JOURNALA.isoformat()} h systemd[1]: Started cron.service.\n" + journal
    z, _ = zrodlo(journal, syslog1)
    (_push, godz) = z.automaty()
    assert [p.start for p in z.przebiegi(godz, od)] == pelne


def test_journal_siegajacy_okna_nie_czyta_sysloga() -> None:
    z, p = zrodlo(cmd(TERAZ - timedelta(days=8), "/x.sh", "root"))
    (push, _godz) = z.automaty()
    z.przebiegi(push, TERAZ - timedelta(days=1))
    assert not any(w[0] == "grep" for w in p.wywolania)
