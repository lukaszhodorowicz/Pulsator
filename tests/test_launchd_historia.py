"""Testy usług ciągłych (KeepAlive) i historii przebiegów źródła launchd."""

from datetime import timedelta
from pathlib import Path

from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla.launchd import ZrodloLaunchd
from tests.conftest import TERAZ
from tests.test_launchd import wydruk_launchctl, zapisz_plist


def test_ciagly_keepalive_chodzi_i_stoi_z_pid_S13_S14(tmp_path: Path) -> None:
    """S13, S14: usługa ciągła (KeepAlive) raportuje chodzi z PID i od kiedy, a gdy stoi -> błąd."""
    zapisz_plist(
        tmp_path,
        "com.jan.daemon.plist",
        {
            "Label": "com.jan.daemon",
            "Program": "/usr/local/bin/moj-serwer",
            "KeepAlive": {"SuccessfulExit": False},
            "RunAtLoad": True,
        },
    )
    komenda = ("launchctl", "print", "gui/501/com.jan.daemon")
    polecenia = UdawanePolecenia(
        {
            komenda: WynikPolecenia(
                0,
                wydruk_launchctl("com.jan.daemon", stan="running", pid=4242, kod="(never exited)"),
                "",
            )
        }
    )
    zegar = StalyZegar(TERAZ)
    zrodlo = ZrodloLaunchd(
        katalog=tmp_path, polecenia=polecenia, zegar=zegar, uid=501, system="Darwin"
    )
    [daemon] = zrodlo.automaty()
    assert daemon.rodzaj == "ciagly"
    assert daemon.harmonogram_slowami == "ciągły, przy logowaniu"
    assert zrodlo.nastepny(daemon) is None

    # S13: chodzi z PID i zachowuje od_kiedy przy tym samym PID
    stan1 = zrodlo.stan_uslugi(daemon)
    assert stan1.stan == "chodzi"
    assert stan1.pid == 4242
    assert stan1.od_kiedy == TERAZ
    assert stan1.restarty == 0

    zegar.chwila = TERAZ + timedelta(minutes=10)
    stan2 = zrodlo.stan_uslugi(daemon)
    assert stan2.stan == "chodzi"
    assert stan2.pid == 4242
    assert stan2.od_kiedy == TERAZ
    assert len(zrodlo.przebiegi(daemon, TERAZ - timedelta(hours=1))) == 1

    # Restart z nowym PID
    zegar.chwila = TERAZ + timedelta(minutes=20)
    polecenia.wyniki[komenda] = WynikPolecenia(
        0, wydruk_launchctl("com.jan.daemon", stan="running", pid=5555, kod=1), ""
    )
    stan3 = zrodlo.stan_uslugi(daemon)
    assert stan3.stan == "chodzi"
    assert stan3.pid == 5555
    assert stan3.od_kiedy == TERAZ + timedelta(minutes=20)
    assert stan3.restarty == 1

    # S14: stoi -> wynik blad
    zegar.chwila = TERAZ + timedelta(minutes=30)
    polecenia.wyniki[komenda] = WynikPolecenia(
        0, wydruk_launchctl("com.jan.daemon", stan="not running", kod=1), ""
    )
    stan4 = zrodlo.stan_uslugi(daemon)
    assert stan4.stan == "stoi"
    assert stan4.pid is None
    przebiegi = zrodlo.przebiegi(daemon, TERAZ - timedelta(hours=1))
    assert przebiegi[-1].wynik == "blad"
    assert przebiegi[-1].kod == 1


def test_ciagly_keepalive_niezaladowany_to_stoi_S14(tmp_path: Path) -> None:
    """S14: niezaładowana usługa KeepAlive jest raportowana jako stoi i daje przebieg błędu."""
    zapisz_plist(
        tmp_path,
        "com.jan.tunel.plist",
        {"Label": "com.jan.tunel", "Program": "/usr/local/bin/tunel", "KeepAlive": True},
    )
    polecenia = UdawanePolecenia(
        {
            ("launchctl", "print", "gui/501/com.jan.tunel"): WynikPolecenia(
                113, "", "Could not find service"
            )
        }
    )
    zrodlo = ZrodloLaunchd(
        katalog=tmp_path, polecenia=polecenia, zegar=StalyZegar(TERAZ), uid=501, system="Darwin"
    )
    [tunel] = zrodlo.automaty()
    assert tunel.rodzaj == "ciagly"
    assert tunel.harmonogram_slowami == "ciągły"
    stan = zrodlo.stan_uslugi(tunel)
    assert stan.stan == "stoi"
    assert stan.pid is None
    przebiegi = zrodlo.przebiegi(tunel, TERAZ - timedelta(hours=1))
    assert len(przebiegi) == 1
    assert przebiegi[0].wynik == "blad"
    assert przebiegi[0].powod == "usługa niezaładowana"


def test_historia_nowy_przebieg_przy_zmianie_kodu_lub_czasu(tmp_path: Path) -> None:
    zapisz_plist(
        tmp_path,
        "com.jan.raport.plist",
        {"Label": "com.jan.raport", "Program": "/bin/true", "StartInterval": 600},
    )
    komenda = ("launchctl", "print", "gui/501/com.jan.raport")
    polecenia = UdawanePolecenia(
        {komenda: WynikPolecenia(0, wydruk_launchctl("com.jan.raport", kod=0), "")}
    )
    zegar = StalyZegar(TERAZ)
    zrodlo = ZrodloLaunchd(
        katalog=tmp_path, polecenia=polecenia, zegar=zegar, uid=501, system="Darwin"
    )
    [raport] = zrodlo.automaty()
    od = TERAZ - timedelta(hours=1)

    p1 = zrodlo.przebiegi(raport, od)
    assert len(p1) == 1
    assert p1[0].wynik == "udany"
    assert p1[0].kod == 0

    # Ten sam czas i ten sam kod wyjścia -> brak duplikatu
    assert len(zrodlo.przebiegi(raport, od)) == 1

    # Zmiana kodu wyjścia w tym samym czasie -> nowy przebieg
    polecenia.wyniki[komenda] = WynikPolecenia(0, wydruk_launchctl("com.jan.raport", kod=2), "")
    p2 = zrodlo.przebiegi(raport, od)
    assert len(p2) == 2
    assert p2[-1].wynik == "blad"
    assert p2[-1].kod == 2

    # Zmiana czasu (bez pola runs) -> nowy przebieg, a nastepny() liczy od ostatniego przebiegu
    zegar.chwila = TERAZ + timedelta(minutes=10)
    polecenia.wyniki[komenda] = WynikPolecenia(0, wydruk_launchctl("com.jan.raport", kod=2), "")
    p3 = zrodlo.przebiegi(raport, od)
    assert len(p3) == 3
    assert p3[-1].start == TERAZ + timedelta(minutes=10)
    zegar.chwila = TERAZ + timedelta(minutes=12)
    assert zrodlo.nastepny(raport) == TERAZ + timedelta(minutes=20)

    # Filtrowanie po parametrze od
    assert len(zrodlo.przebiegi(raport, TERAZ + timedelta(minutes=5))) == 2


def test_historia_z_licznikiem_runs_nie_duplikuje_bez_nowego_uruchomienia(tmp_path: Path) -> None:
    zapisz_plist(
        tmp_path,
        "com.jan.dzienny.plist",
        {
            "Label": "com.jan.dzienny",
            "Program": "/bin/true",
            "StartCalendarInterval": {"Hour": 3, "Minute": 0},
        },
    )
    komenda = ("launchctl", "print", "gui/501/com.jan.dzienny")
    polecenia = UdawanePolecenia(
        {komenda: WynikPolecenia(0, wydruk_launchctl("com.jan.dzienny", kod=0, uruchomienia=5), "")}
    )
    zegar = StalyZegar(TERAZ)
    zrodlo = ZrodloLaunchd(
        katalog=tmp_path, polecenia=polecenia, zegar=zegar, uid=501, system="Darwin"
    )
    [dzienny] = zrodlo.automaty()
    od = TERAZ - timedelta(hours=1)

    assert len(zrodlo.przebiegi(dzienny, od)) == 1
    zegar.chwila = TERAZ + timedelta(minutes=5)
    assert len(zrodlo.przebiegi(dzienny, od)) == 1

    zegar.chwila = TERAZ + timedelta(days=1)
    polecenia.wyniki[komenda] = WynikPolecenia(
        0, wydruk_launchctl("com.jan.dzienny", kod=0, uruchomienia=6), ""
    )
    przebiegi = zrodlo.przebiegi(dzienny, od)
    assert len(przebiegi) == 2
    assert przebiegi[-1].start == TERAZ + timedelta(days=1)


def test_porowy_nigdy_nie_uruchomiony_pierwszy_start_i_sygnal(tmp_path: Path) -> None:
    zapisz_plist(
        tmp_path,
        "com.jan.nowy.plist",
        {"Label": "com.jan.nowy", "Program": "/bin/true", "StartInterval": 300},
    )
    komenda = ("launchctl", "print", "gui/501/com.jan.nowy")
    polecenia = UdawanePolecenia(
        {
            komenda: WynikPolecenia(
                0, wydruk_launchctl("com.jan.nowy", stan="waiting", kod="(never exited)"), ""
            )
        }
    )
    zegar = StalyZegar(TERAZ)
    zrodlo = ZrodloLaunchd(
        katalog=tmp_path, polecenia=polecenia, zegar=zegar, uid=501, system="Darwin"
    )
    [nowy] = zrodlo.automaty()
    od = TERAZ - timedelta(hours=1)

    assert zrodlo.przebiegi(nowy, od) == []

    # Pierwszy start w trakcie działania
    polecenia.wyniki[komenda] = WynikPolecenia(
        0, wydruk_launchctl("com.jan.nowy", stan="running", pid=700, kod="(never exited)"), ""
    )
    p1 = zrodlo.przebiegi(nowy, od)
    assert len(p1) == 1
    assert p1[0].wynik == "ruszyl"

    # Zabicie sygnałem
    zegar.chwila = TERAZ + timedelta(minutes=1)
    polecenia.wyniki[komenda] = WynikPolecenia(
        0,
        wydruk_launchctl("com.jan.nowy", stan="not running", kod=None, sygnal="Killed: 9"),
        "",
    )
    p2 = zrodlo.przebiegi(nowy, od)
    assert len(p2) == 2
    assert p2[-1].wynik == "blad"
    assert p2[-1].powod == "sygnał Killed: 9"
