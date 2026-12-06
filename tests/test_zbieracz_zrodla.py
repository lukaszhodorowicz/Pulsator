"""Testy zbieracza z prawdziwymi źródłami launchd i Windows na udawanych poleceniach."""

from datetime import timedelta
from pathlib import Path

from pulsator.baza import Baza
from pulsator.panel import domyslne_zrodla
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.widok import stan_panelu
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla.harmonogram_windows import SCHTASKS, ZrodloHarmonogramWindows
from pulsator.zrodla.launchd import ZrodloLaunchd
from tests.conftest import TERAZ
from tests.test_launchd import wydruk_launchctl, zapisz_plist
from tests.test_zrodlo_windows import wydruk_en

KOPIA = ("launchctl", "print", "gui/501/com.jan.kopia")
SERWER = ("launchctl", "print", "gui/501/com.jan.serwer")


def _launchd(tmp_path: Path, polecenia: UdawanePolecenia, zegar: StalyZegar) -> ZrodloLaunchd:
    return ZrodloLaunchd(
        katalog=tmp_path, polecenia=polecenia, zegar=zegar, uid=501, system="Darwin"
    )


def test_launchd_historia_przebiegow_rosnie_miedzy_obiegami_S9(baza: Baza, tmp_path: Path) -> None:
    """S9: źródło launchd żyje między obiegami, więc kolejne zakończenia trafiają do bazy."""
    zapisz_plist(
        tmp_path,
        "com.jan.kopia.plist",
        {"Label": "com.jan.kopia", "Program": "/bin/kopia", "StartInterval": 60},
    )
    polecenia = UdawanePolecenia(
        {KOPIA: WynikPolecenia(0, wydruk_launchctl("com.jan.kopia", kod=0, uruchomienia=1), "")}
    )
    zegar = StalyZegar(TERAZ)
    zrodla = {"launchd": _launchd(tmp_path, polecenia, zegar)}

    zbierz(baza, zrodla, zegar.teraz())
    zegar.chwila = TERAZ + timedelta(minutes=1)
    polecenia.wyniki[KOPIA] = WynikPolecenia(
        0, wydruk_launchctl("com.jan.kopia", kod=1, uruchomienia=2), ""
    )
    raport = zbierz(baza, zrodla, zegar.teraz())

    assert raport.przebiegi == 1
    assert [p.wynik for p in baza.przebiegi("launchd:com.jan.kopia")] == ["udany", "blad"]
    (a,) = stan_panelu(baza, zegar.teraz())["automaty"]
    assert a["stan"] == "padlo"


def test_launchd_stan_uslugi_ciaglej_trafia_do_bazy_S13_S14(baza: Baza, tmp_path: Path) -> None:
    """S13, S14: stan usługi KeepAlive z launchd zapisuje się w bazie (chodzi od, potem stoi)."""
    zapisz_plist(
        tmp_path,
        "com.jan.serwer.plist",
        {"Label": "com.jan.serwer", "Program": "/bin/serwer", "KeepAlive": True},
    )
    wydruk = wydruk_launchctl("com.jan.serwer", stan="running", pid=42, kod="(never exited)")
    polecenia = UdawanePolecenia({SERWER: WynikPolecenia(0, wydruk, "")})
    zegar = StalyZegar(TERAZ)
    zrodla = {"launchd": _launchd(tmp_path, polecenia, zegar)}

    zbierz(baza, zrodla, zegar.teraz())
    stan = baza.stan_uslugi("launchd:com.jan.serwer")
    assert stan is not None
    assert (stan.stan, stan.od, stan.restarty) == ("chodzi", TERAZ, 0)

    zegar.chwila = TERAZ + timedelta(minutes=1)
    polecenia.wyniki[SERWER] = WynikPolecenia(
        0, wydruk_launchctl("com.jan.serwer", stan="not running", kod=1), ""
    )
    zbierz(baza, zrodla, zegar.teraz())
    stan = baza.stan_uslugi("launchd:com.jan.serwer")
    assert stan is not None and stan.stan == "stoi"
    (a,) = stan_panelu(baza, zegar.teraz())["automaty"]
    assert a["stan"] == "stoi"


def test_windows_historia_przebiegow_rosnie_miedzy_obiegami_S9(baza: Baza) -> None:
    """S9: kolejne Last Run Time z Harmonogramu Windows dają kolejne przebiegi w bazie."""
    polecenia = UdawanePolecenia({tuple(SCHTASKS): WynikPolecenia(0, wydruk_en(), "")})
    zrodlo = ZrodloHarmonogramWindows(polecenia, "PC", uzytkownik="jan", system="Windows")
    zrodlo.strefa = TERAZ.tzinfo
    zrodla = {"harmonogram": zrodlo}

    zbierz(baza, zrodla, TERAZ)
    polecenia.wyniki[tuple(SCHTASKS)] = WynikPolecenia(
        0, wydruk_en(ostatni="12/6/2026 10:00:00 AM", wynik="1"), ""
    )
    zbierz(baza, zrodla, TERAZ + timedelta(minutes=1))

    (raport,) = [a for a in baza.automaty() if a.nazwa == "\\Raport"]
    assert [p.wynik for p in baza.przebiegi(raport.id)] == ["udany", "blad"]


def test_domyslne_zrodla_obejmuja_launchd_i_windows_na_stale() -> None:
    """Launchd i Windows żyją między obiegami; cron i systemd powstają co obieg od nowa."""
    polecenia = UdawanePolecenia()
    zrodla = domyslne_zrodla(StalyZegar(TERAZ), polecenia)
    pierwsze, drugie = zrodla(), zrodla()
    assert set(pierwsze) == {"cron", "systemd", "launchd", "harmonogram"}
    assert isinstance(pierwsze["launchd"], ZrodloLaunchd)
    assert isinstance(pierwsze["harmonogram"], ZrodloHarmonogramWindows)
    assert pierwsze["launchd"] is drugie["launchd"]
    assert pierwsze["harmonogram"] is drugie["harmonogram"]
    assert pierwsze["cron"] is not drugie["cron"]
    assert pierwsze["systemd"] is not drugie["systemd"]
    assert polecenia.wywolania == []
