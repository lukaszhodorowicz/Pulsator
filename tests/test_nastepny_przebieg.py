"""Testy następnego przebiegu dalszego niż 12 godz. w źródłach i /api/stan (S5, S6, S7)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.panel import utworz_aplikacje
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.widok import NAPRZOD, stan_panelu
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron
from pulsator.zrodla.harmonogram_windows import SCHTASKS, ZrodloHarmonogramWindows
from pulsator.zrodla.launchd import ZrodloLaunchd
from pulsator.zrodla.systemd import SYSTEMCTL, ZrodloSystemd
from tests.conftest import nowy_dostep, zaloguj
from tests.test_launchd import wydruk_launchctl, zapisz_plist
from tests.test_zrodlo_windows import NAGLOWEK_EN
from tests.test_zrodlo_windows import wiersz as wiersz_windows

NIEDZIELA_1935 = datetime(2026, 12, 6, 19, 35, tzinfo=UTC)
OK = WynikPolecenia


def _zbierz_cron(baza: Baza, crontab: str, teraz: datetime) -> dict[str, Any]:
    polecenia = UdawanePolecenia({("crontab", "-l"): OK(0, crontab, "")})
    zrodlo = ZrodloCron(polecenia, StalyZegar(teraz), strefa=UTC, maszyna="m", uzytkownik="jan")
    zbierz(baza, {"cron": zrodlo}, teraz)
    return {a["nazwa"]: a for a in stan_panelu(baza, teraz)["automaty"]}


def test_S5_S6_cron_codziennie_tygodniowy_i_co_30_min(baza: Baza) -> None:
    """S5, S6: codziennie 18:55 ma nastepny jutro, tygodniowy za tydzień, co 30 min bez zmian."""
    crontab = (
        "55 18 * * * /bin/sklep.sh  # statystyki-sklepu\n"
        "30 4 * * 0 /bin/przeglad.sh  # Cotygodniowy przegląd\n"
        "*/30 * * * * /bin/poczta.sh  # Poczta\n"
    )
    mapa = _zbierz_cron(baza, crontab, NIEDZIELA_1935)

    sklep = mapa["statystyki-sklepu"]
    assert sklep["nastepny"] == datetime(2026, 12, 7, 18, 55, tzinfo=UTC).isoformat()
    assert len(sklep["przyszle"]) == NAPRZOD
    assert sum(sklep["przyszle"]) == 0

    przeglad = mapa["Cotygodniowy przegląd"]
    assert przeglad["nastepny"] == datetime(2026, 12, 13, 4, 30, tzinfo=UTC).isoformat()
    assert sum(przeglad["przyszle"]) == 0

    poczta = mapa["Poczta"]
    assert poczta["nastepny"] == datetime(2026, 12, 6, 20, 0, tzinfo=UTC).isoformat()
    assert sum(poczta["przyszle"]) == 24


def test_S5_S6_systemd_timer_dalej_niz_12h(baza: Baza) -> None:
    """S5, S6: timer systemd z porą za 3 dni ma nastepny w /api/stan, a oś doby zostaje 12 godz."""
    za_3_dni = NIEDZIELA_1935 + timedelta(days=3)
    usec = int(za_3_dni.timestamp() * 1_000_000)
    timery = f'[{{"unit":"kopia.timer","activates":"kopia.service","next":{usec}}}]'
    show_timer = "FragmentPath=/home/jan/.config/systemd/user/kopia.timer\n"
    show_svc = (
        "Description=Kopia\n"
        "FragmentPath=/home/jan/.config/systemd/user/kopia.service\n"
        "ExecStart={ argv[]=/bin/kopia ; }\n"
    )
    pola = "Description,FragmentPath,ExecStart,ActiveState,ActiveEnterTimestamp,NRestarts"
    polecenia = UdawanePolecenia(
        {
            (*SYSTEMCTL, "list-timers", "--all", "-o", "json"): OK(0, timery, ""),
            (*SYSTEMCTL, "show", "--timestamp=unix", "-p", pola, "kopia.timer"): OK(
                0, show_timer, ""
            ),
            (*SYSTEMCTL, "show", "--timestamp=unix", "-p", pola, "kopia.service"): OK(
                0, show_svc, ""
            ),
            (*SYSTEMCTL, "list-unit-files", "--type=service", "--state=enabled", "-o", "json"): OK(
                0, "[]", ""
            ),
        }
    )
    zbierz(baza, {"systemd": ZrodloSystemd(polecenia, "m")}, NIEDZIELA_1935)
    (a,) = stan_panelu(baza, NIEDZIELA_1935)["automaty"]
    assert a["nastepny"] == za_3_dni.isoformat()
    assert sum(a["przyszle"]) == 0


def test_S5_S6_launchd_dalej_niz_12h(baza: Baza, tmp_path: Path) -> None:
    """S5, S6: LaunchAgent tygodniowy ma nastepny w /api/stan mimo > 12 godz., oś pusta."""
    zapisz_plist(
        tmp_path,
        "com.jan.przeglad.plist",
        {
            "Label": "com.jan.przeglad",
            "Program": "/bin/przeglad",
            "StartCalendarInterval": {"Weekday": 0, "Hour": 4, "Minute": 30},
        },
    )
    polecenia = UdawanePolecenia(
        {
            ("launchctl", "print", "gui/501/com.jan.przeglad"): OK(
                0, wydruk_launchctl("com.jan.przeglad", kod=0, uruchomienia=1), ""
            )
        }
    )
    zrodlo = ZrodloLaunchd(
        katalog=tmp_path,
        polecenia=polecenia,
        zegar=StalyZegar(NIEDZIELA_1935),
        uid=501,
        system="Darwin",
    )
    zbierz(baza, {"launchd": zrodlo}, NIEDZIELA_1935)
    (a,) = stan_panelu(baza, NIEDZIELA_1935)["automaty"]
    assert a["nastepny"] == datetime(2026, 12, 13, 4, 30, tzinfo=UTC).isoformat()
    assert sum(a["przyszle"]) == 0


def test_S5_S6_harmonogram_windows_dalej_niz_12h(baza: Baza) -> None:
    """S5, S6: zadanie Harmonogramu Windows z terminem za 5 dni ma nastepny w /api/stan."""
    wydruk = "\r\n".join(
        [
            NAGLOWEK_EN,
            wiersz_windows(
                "\\Raport", "12/11/2026 7:00:00 AM", "N/A", "0", "PC\\jan", "C:\\r.bat"
            ),
        ]
    )
    polecenia = UdawanePolecenia({tuple(SCHTASKS): OK(0, wydruk, "")})
    zrodlo = ZrodloHarmonogramWindows(
        polecenia, "PC", uzytkownik="jan", strefa=UTC, system="Windows"
    )
    zbierz(baza, {"harmonogram": zrodlo}, NIEDZIELA_1935)
    (a,) = stan_panelu(baza, NIEDZIELA_1935)["automaty"]
    assert a["nastepny"] == datetime(2026, 12, 11, 7, 0, tzinfo=UTC).isoformat()
    assert sum(a["przyszle"]) == 0


def test_S5_S7_nowy_automat_ze_skilla_ma_nastepny_jutro_1855(baza: Baza) -> None:
    """S5, S7: nowy automat ze skilla 18:55 założony o 19:35 ma nastepny jutro 18:55."""
    zegar = StalyZegar(NIEDZIELA_1935)
    app = utworz_aplikacje(
        baza=baza, zegar=zegar, harmonogram=UdawanyHarmonogram(), dostep=nowy_dostep(zegar)
    )
    klient = zaloguj(TestClient(app))
    odp = klient.post(
        "/api/automaty",
        json={
            "skill": "statystyki-sklepu",
            "pora": {"tryb": "dzien", "godzina": "18:55"},
            "grupa": "Inne",
        },
    )
    assert odp.status_code == 201
    aid = odp.json()["id"]
    (wiersz,) = klient.get("/api/stan").json()["automaty"]
    assert klient.get(f"/api/automat/{aid}").json()["nastepny"] == wiersz["nastepny"]
    nast = datetime.fromisoformat(wiersz["nastepny"]).astimezone()
    assert (nast.date() - NIEDZIELA_1935.astimezone().date()).days == 1
    assert (nast.hour, nast.minute) == (18, 55)
    assert sum(wiersz["przyszle"]) == 0

    # Kolejny obieg zbieracza z crontaba też zachowuje nastepny = jutro 18:55.
    crontab = f"55 18 * * * /opt/pulsator uruchom {aid} # {aid}\n"
    zrodlo = ZrodloCron(
        UdawanePolecenia({("crontab", "-l"): OK(0, crontab, "")}), zegar, strefa=UTC
    )
    zbierz(baza, {"cron": zrodlo}, NIEDZIELA_1935)
    (po_obiegu,) = klient.get("/api/stan").json()["automaty"]
    assert po_obiegu["nastepny"] == datetime(2026, 12, 7, 18, 55, tzinfo=UTC).isoformat()
