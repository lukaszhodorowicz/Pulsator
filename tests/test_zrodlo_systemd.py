"""Testy źródła systemd na udawanych wydrukach systemctl i journalctl (S10, S13, S14)."""

import json
from datetime import UTC, datetime, timedelta

from pulsator.model import Automat
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zrodla import ZrodloAutomatow
from pulsator.zrodla.systemd import POLA_SHOW, ZrodloSystemd, krotka_nazwa
from tests.conftest import TERAZ

DOM = "/home/jan/.config/systemd/user"
NASTEPNY = TERAZ + timedelta(hours=2)
TIMERY = [
    {"next": int(NASTEPNY.timestamp() * 1e6), "left": 0, "last": None, "passed": None,
     "unit": "kopia.timer", "activates": "kopia.service"},
    {"next": 1, "left": 0, "last": None, "passed": None,
     "unit": "pakiet.timer", "activates": "pakiet.service"},
]  # fmt: skip
PLIKI = [
    {"unit_file": "kopia.service", "state": "enabled", "preset": None},
    {"unit_file": "serwer.service", "state": "enabled", "preset": None},
    {"unit_file": "pipewire.service", "state": "enabled", "preset": "enabled"},
    {"unit_file": "szablon@.service", "state": "enabled", "preset": None},
]
OD = int((TERAZ - timedelta(days=1)).timestamp())


def ok(wyjscie: str) -> WynikPolecenia:
    return WynikPolecenia(0, wyjscie, "")


def show(jednostka: str) -> tuple[str, ...]:
    return ("systemctl", "--user", "show", "--timestamp=unix", "-p", POLA_SHOW, jednostka)


def jednostka(sciezka: str, opis: str = "", **reszta: str) -> WynikPolecenia:
    linie = [f"Description={opis}", f"FragmentPath={sciezka}"]
    linie += [f"{k}={v}" for k, v in reszta.items()]
    return ok("\n".join(linie) + "\n")


def system(serwer_stan: str = "active") -> UdawanePolecenia:
    start = int((TERAZ - timedelta(hours=5)).timestamp())
    return UdawanePolecenia(
        {
            ("systemctl", "--user", "list-timers", "--all", "-o", "json"): ok(json.dumps(TIMERY)),
            ("systemctl", "--user", "list-unit-files", "--type=service", "--state=enabled",
             "-o", "json"): ok(json.dumps(PLIKI)),
            show("kopia.timer"): jednostka(f"{DOM}/kopia.timer", "Kopia co noc"),
            show("kopia.service"): jednostka(
                f"{DOM}/kopia.service", "Kopia zapasowa",
                ExecStart="{ path=/usr/bin/restic ; argv[]=/usr/bin/restic backup /dom ; }",
            ),
            show("pakiet.timer"): jednostka("/usr/lib/systemd/user/pakiet.timer"),
            show("pakiet.service"): jednostka("/usr/lib/systemd/user/pakiet.service"),
            show("serwer.service"): jednostka(
                f"{DOM}/serwer.service", "Serwer panelu", ActiveState=serwer_stan,
                ActiveEnterTimestamp=f"@{start}", NRestarts="3",
            ),
            show("pipewire.service"): jednostka("/usr/lib/systemd/user/pipewire.service"),
        }
    )  # fmt: skip


def wpis(minuty: float, tekst: str, systemd: bool = True) -> str:
    chwila = TERAZ - timedelta(minutes=minuty)
    dane = {
        "__REALTIME_TIMESTAMP": str(int(chwila.timestamp() * 1_000_000)),
        "MESSAGE": tekst,
        "SYSLOG_IDENTIFIER": "systemd" if systemd else "restic",
    }
    return json.dumps(dane)


def zrodlo(polecenia: UdawanePolecenia) -> ZrodloSystemd:
    return ZrodloSystemd(polecenia, "laptop")


def dziennik(polecenia: UdawanePolecenia, *wiersze: str) -> None:
    klucz = ("journalctl", "--user", "-u", "kopia.service", "-o", "json", "--since", f"@{OD}")
    polecenia.wyniki[klucz] = ok("\n".join(wiersze) + "\n")


def kopia() -> Automat:
    return Automat(id="systemd:kopia.service", maszyna="laptop", zrodlo="systemd",
                   nazwa="Kopia zapasowa", polecenie="")  # fmt: skip


def test_timer_uzytkownika_jest_automatem_z_opisem_i_poleceniem() -> None:
    z: ZrodloAutomatow = zrodlo(system())
    automaty = {a.id: a for a in z.automaty()}
    a = automaty["systemd:kopia.service"]
    assert (a.nazwa, a.polecenie, a.rodzaj, a.zrodlo, a.maszyna) == (
        "Kopia zapasowa", "/usr/bin/restic backup /dom", "porowy", "systemd", "laptop"
    )  # fmt: skip


def test_S10_jednostki_z_usr_i_szablony_sa_pominiete() -> None:
    ids = {a.id for a in zrodlo(system()).automaty()}
    assert ids == {"systemd:kopia.service", "systemd:serwer.service"}


def test_usluga_bez_timera_wlaczona_na_stale_jest_ciagla() -> None:
    automaty = {a.id: a for a in zrodlo(system()).automaty()}
    assert automaty["systemd:serwer.service"].rodzaj == "ciagly"
    assert automaty["systemd:kopia.service"].rodzaj == "porowy"


def test_S13_chodzaca_usluga_ma_stan_od_kiedy_i_restarty() -> None:
    z = zrodlo(system())
    serwer = next(a for a in z.automaty() if a.rodzaj == "ciagly")
    stan = z.stan_uslugi(serwer)
    assert stan is not None
    assert (stan.stan, stan.od, stan.restarty) == ("chodzi", TERAZ - timedelta(hours=5), 3)
    assert stan.kafel == "dziala"
    assert z.nastepny(serwer) is None


def test_S14_stojaca_usluga_liczy_sie_jako_padla() -> None:
    z = zrodlo(system(serwer_stan="failed"))
    serwer = next(a for a in z.automaty() if a.rodzaj == "ciagly")
    stan = z.stan_uslugi(serwer)
    assert stan is not None
    assert (stan.stan, stan.od, stan.kafel) == ("stoi", None, "padlo")


def test_nastepny_przebieg_z_pola_next_timera() -> None:
    z = zrodlo(system())
    z.automaty()
    assert z.nastepny(kopia()) == NASTEPNY
    assert zrodlo(system()).nastepny(kopia()) == NASTEPNY


def test_przebiegi_z_dziennika_udany_blad_i_trwajacy() -> None:
    p = system()
    dziennik(
        p,
        wpis(120, "Starting kopia.service - Kopia zapasowa..."),
        wpis(119, "zapisano 10 plikow", systemd=False),
        wpis(118, "kopia.service: Deactivated successfully."),
        wpis(118, "Finished kopia.service - Kopia zapasowa."),
        wpis(60, "Starting kopia.service - Kopia zapasowa..."),
        wpis(59.5, "Starting backup", systemd=False),
        wpis(59, "kopia.service: Main process exited, code=exited, status=3/NOTIMPLEMENTED"),
        wpis(59, "kopia.service: Failed with result 'exit-code'."),
        wpis(59, "Failed to start kopia.service - Kopia zapasowa."),
        wpis(1, "Starting kopia.service - Kopia zapasowa..."),
    )
    przebiegi = zrodlo(p).przebiegi(kopia(), TERAZ - timedelta(days=1))
    assert [x.wynik for x in przebiegi] == ["udany", "blad", "ruszyl"]
    udany, blad, trwa = przebiegi
    assert (udany.start, udany.czas_s, udany.kod) == (TERAZ - timedelta(minutes=120), 120.0, 0)
    assert udany.koniec_wydruku == "zapisano 10 plikow"
    assert (blad.czas_s, blad.kod) == (60.0, 3)
    assert blad.powod == "Failed with result 'exit-code'."
    assert (trwa.koniec, trwa.czas_s) == (None, None)


def test_samo_finished_tez_jest_udane() -> None:
    p = system()
    dziennik(p, wpis(10, "Starting kopia.service - K..."), wpis(5, "Finished kopia.service - K."))
    (przebieg,) = zrodlo(p).przebiegi(kopia(), TERAZ - timedelta(days=1))
    assert (przebieg.wynik, przebieg.czas_s) == ("udany", 300.0)


def test_przebiegi_sprzed_od_sa_pominiete() -> None:
    p = system()
    dziennik(p, wpis(60 * 25, "Starting kopia.service - K..."), wpis(5, "Finished kopia.service."))
    assert zrodlo(p).przebiegi(kopia(), TERAZ - timedelta(days=1)) == []


def test_bez_systemd_zrodlo_niedostepne_i_puste() -> None:
    z = zrodlo(UdawanePolecenia())
    assert not z.dostepne()
    assert z.automaty() == []
    assert z.przebiegi(kopia(), datetime(2026, 1, 1, tzinfo=UTC)) == []
    assert z.stan_uslugi(kopia()) is None


def test_odczyt_nie_zmienia_systemu() -> None:
    p = system()
    z = zrodlo(p)
    for a in z.automaty():
        z.przebiegi(a, TERAZ - timedelta(days=1))
        z.nastepny(a)
        z.stan_uslugi(a)
    zapisy = {"start", "stop", "restart", "enable", "disable", "edit", "kill", "set-property"}
    assert not [w for w in p.wywolania if zapisy & set(w)]


def test_terminy_timera_to_najblizszy_termin_w_oknie() -> None:
    """S6: timer zna tylko najbliższy termin."""
    z = zrodlo(system())
    z.automaty()
    assert z.terminy(kopia(), NASTEPNY, NASTEPNY + timedelta(hours=1)) == [NASTEPNY]
    assert z.terminy(kopia(), NASTEPNY + timedelta(seconds=1), NASTEPNY + timedelta(hours=1)) == []


POCZTA = (
    "Wysyła zaplanowane maile z kolejki wysylka.py (bufor z oknem cofnięcia), co minutę"
    " (automat z laptopa, D-1)"
)


def test_S9_krotka_nazwa_z_opisu_jednostki() -> None:
    """S9: nazwa automatu to opis jednostki obcięty przed nawiasem i dwukropkiem."""
    assert (
        krotka_nazwa("Odświeżanie indeksu: co 5 min odświeża indeks", "puls.service")
        == "Odświeżanie indeksu"
    )
    assert krotka_nazwa(POCZTA, "automat-poczta.service") == (
        "Wysyła zaplanowane maile z kolejki wysylka.py"
    )
    assert krotka_nazwa("Kopia zapasowa.  ", "kopia.service") == "Kopia zapasowa"


def test_S9_pusty_krotki_albo_dlugi_opis_daje_nazwe_jednostki() -> None:
    """S9: poniżej 3 albo powyżej 60 znaków zostaje nazwa jednostki bez ».service«."""
    assert krotka_nazwa("", "automat-poczta.service") == "automat-poczta"
    assert krotka_nazwa("Ab: reszta", "ab.service") == "ab"
    assert krotka_nazwa("x" * 61 + " (uwaga)", "dlugi.service") == "dlugi"
    assert krotka_nazwa("x" * 60, "rowno.service") == "x" * 60


def test_S9_automat_ma_krotka_nazwe_i_pelny_opis() -> None:
    """S9: automat z systemd niesie krótką nazwę, a pełny Description w polu opis."""
    p = system()
    p.wyniki[show("kopia.service")] = jednostka(f"{DOM}/kopia.service", POCZTA)
    a = next(a for a in zrodlo(p).automaty() if a.id == "systemd:kopia.service")
    assert (a.nazwa, a.opis) == ("Wysyła zaplanowane maile z kolejki wysylka.py", POCZTA)
