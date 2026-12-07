"""Testy POST /api/automat/{id}/usun, blokad 409/403/CSRF i listy do_usuniecia w szczegółach."""

import json
import plistlib
from datetime import timedelta
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.harmonogram import UdawanyHarmonogram
from pulsator.model import Automat, Przebieg, Rodzaj, Zrodlo
from pulsator.panel import utworz_aplikacje
from pulsator.sterowanie import Sterownik, SterownikPulsatora
from pulsator.sterowanie.cron import DOPISEK, SterownikCron
from pulsator.sterowanie.launchd import SterownikLaunchd
from pulsator.sterowanie.systemd import SterownikSystemd
from pulsator.sterowanie.windows import SterownikWindows
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj

OK = WynikPolecenia(0, "", "")
SC = ["systemctl", "--user"]


def _dodaj(
    baza: Baza,
    id_: str = "a1",
    zrodlo: Zrodlo = "cron",
    wstrzymany: bool = False,
    rodzaj: Rodzaj = "porowy",
    polecenie: str = "/home/u/kopia.sh",
) -> Automat:
    a = Automat(
        id=id_,
        maszyna="m",
        zrodlo=zrodlo,
        nazwa=f"Automat {id_}",
        polecenie=polecenie,
        harmonogram_slowami="codziennie 03:00",
        rodzaj=rodzaj,
        wstrzymany=wstrzymany,
    )
    baza.zapisz_automat(a)
    baza.dodaj_przebieg(Przebieg(automat_id=id_, start=TERAZ - timedelta(hours=1), wynik="udany"))
    baza.zapisz_terminy(id_, [TERAZ + timedelta(hours=1)], TERAZ)
    return a


def _klient(baza: Baza, sterowniki: dict[str, Sterownik] | None = None) -> TestClient:
    return zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                sterowniki=sterowniki,
                dostep=nowy_dostep(),
            )
        )
    )


def test_S31_usun_niewstrzymany_daje_409_najpierw_wstrzymaj(baza: Baza) -> None:
    """Automat niewstrzymany zwraca 409 z komunikatem »najpierw wstrzymaj« i zostaje w bazie."""
    harmonogram = UdawanyHarmonogram()
    _dodaj(baza, id_="pulsator:p1", zrodlo="pulsator", wstrzymany=False)
    klient = _klient(baza, {"pulsator": SterownikPulsatora(harmonogram)})

    odp = klient.post("/api/automat/pulsator:p1/usun")
    assert odp.status_code == 409
    assert "najpierw wstrzymaj" in odp.json()["blad"].lower()
    assert harmonogram.wywolania == []
    assert baza.automat("pulsator:p1") is not None
    assert [a["id"] for a in klient.get("/api/stan").json()["automaty"]] == ["pulsator:p1"]


def test_usun_nieznany_automat_daje_404(baza: Baza) -> None:
    klient = _klient(baza, {"pulsator": SterownikPulsatora(UdawanyHarmonogram())})
    assert klient.post("/api/automat/brak/usun").status_code == 404


def test_S33_usun_wymaga_logowania_i_csrf(baza: Baza) -> None:
    """S33: POST /api/automat/{id}/usun odrzuca brak sesji (401) i zły/brak tokenu CSRF (403)."""
    harmonogram = UdawanyHarmonogram()
    _dodaj(baza, id_="pulsator:p1", zrodlo="pulsator", wstrzymany=True)
    app = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        sterowniki={"pulsator": SterownikPulsatora(harmonogram)},
        dostep=nowy_dostep(),
    )
    klient = TestClient(app)
    assert klient.post("/api/automat/pulsator:p1/usun").status_code == 401
    zaloguj(klient)
    token = klient.headers.pop("X-CSRF-Token")
    assert klient.post("/api/automat/pulsator:p1/usun").status_code == 403
    assert (
        klient.post(
            "/api/automat/pulsator:p1/usun", headers={"X-CSRF-Token": "0" * len(token)}
        ).status_code
        == 403
    )
    assert (
        klient.post(
            "/api/automat/pulsator:p1/usun",
            headers={"X-CSRF-Token": token, "origin": "http://obcy.example"},
        ).status_code
        == 403
    )
    assert harmonogram.wywolania == []
    assert baza.automat("pulsator:p1") is not None


def test_S31_usun_pulsator_usuwa_automat_i_przebiegi_ze_stanu(baza: Baza) -> None:
    """Po usunięciu automat Pulsatora i jego przebiegi znikają z bazy oraz z /api/stan."""
    harmonogram = UdawanyHarmonogram()
    _dodaj(baza, id_="pulsator:p1", zrodlo="pulsator", wstrzymany=True)
    _dodaj(baza, id_="pulsator:p2", zrodlo="pulsator", wstrzymany=False)
    klient = _klient(baza, {"pulsator": SterownikPulsatora(harmonogram)})

    odp = klient.post("/api/automat/pulsator:p1/usun")
    assert odp.status_code == 200
    assert odp.json() == {"id": "pulsator:p1", "usuniety": True}
    assert harmonogram.wywolania == [("usun", "pulsator:p1")]
    assert baza.automat("pulsator:p1") is None
    assert baza.przebiegi("pulsator:p1") == []
    assert klient.get("/api/automat/pulsator:p1").status_code == 404
    assert [a["id"] for a in klient.get("/api/stan").json()["automaty"]] == ["pulsator:p2"]


def test_S31_usun_cron_przez_api_tworzy_kopie_i_znika_ze_stanu(baza: Baza, tmp_path: Path) -> None:
    w1 = "30 2 * * * /home/u/kopia.sh # Kopia"
    w2 = "*/5 * * * * /home/u/inny.sh # Inny"
    stary = f"#{w1}{DOPISEK}\n{w2}\n"
    kopie = tmp_path / "kopie-crontaba"
    nowy = kopie / "crontab-nowy.txt"
    system = UdawanePolecenia(
        {("crontab", "-l"): WynikPolecenia(0, stary, ""), ("crontab", str(nowy)): OK}
    )
    sterownik = SterownikCron(
        system, StalyZegar(TERAZ), katalog_kopii=kopie, python="/opt/py", uzytkownik="u"
    )
    a1 = sterownik._zrodlo.automat_z_wiersza(w1)
    assert a1 is not None
    _dodaj(baza, id_=a1.id, zrodlo="cron", wstrzymany=True, polecenie=a1.polecenie)
    _dodaj(baza, id_="cron:inny", zrodlo="cron", wstrzymany=False)

    klient = _klient(baza, {"cron": sterownik})
    odp = klient.post(f"/api/automat/{a1.id}/usun")
    assert odp.status_code == 200
    assert list(kopie.glob("crontab-2026*.txt"))
    assert nowy.read_text(encoding="utf-8") == f"{w2}\n"
    assert [a["id"] for a in klient.get("/api/stan").json()["automaty"]] == ["cron:inny"]


def test_S31_usun_systemd_przez_api_i_403_spoza_katalogu(baza: Baza, tmp_path: Path) -> None:
    jednostki = tmp_path / "systemd-user"
    kopie = tmp_path / "kopie-systemd"
    jednostki.mkdir()
    t_plik = jednostki / "kopia.timer"
    s_plik = jednostki / "kopia.service"
    t_plik.write_text("[Timer]\n", encoding="utf-8")
    s_plik.write_text("[Service]\n", encoding="utf-8")

    system = UdawanePolecenia(
        {
            (*SC, "list-timers", "--all", "-o", "json"): WynikPolecenia(
                0, json.dumps([{"unit": "kopia.timer", "activates": "kopia.service"}]), ""
            ),
            (*SC, "show", "-p", "FragmentPath", "kopia.timer"): WynikPolecenia(
                0, f"FragmentPath={t_plik}\n", ""
            ),
            (*SC, "show", "-p", "FragmentPath", "kopia.service"): WynikPolecenia(
                0, f"FragmentPath={s_plik}\n", ""
            ),
            (*SC, "show", "-p", "FragmentPath", "obcy.timer"): WynikPolecenia(
                0, "FragmentPath=/usr/lib/systemd/user/obcy.timer\n", ""
            ),
            (*SC, "show", "-p", "FragmentPath", "obcy.service"): WynikPolecenia(
                0, "FragmentPath=/usr/lib/systemd/user/obcy.service\n", ""
            ),
            (*SC, "stop", "kopia.timer"): OK,
            (*SC, "disable", "kopia.timer"): OK,
            (*SC, "stop", "kopia.service"): OK,
            (*SC, "disable", "kopia.service"): OK,
            (*SC, "daemon-reload"): OK,
        }
    )
    sterownik = SterownikSystemd(
        system, zegar=StalyZegar(TERAZ), katalog_kopii=kopie, katalog_jednostek=jednostki
    )
    _dodaj(baza, id_="systemd:kopia.service", zrodlo="systemd", wstrzymany=True)
    _dodaj(baza, id_="systemd:obcy.service", zrodlo="systemd", wstrzymany=True)
    klient = _klient(baza, {"systemd": sterownik})

    odmowa = klient.post("/api/automat/systemd:obcy.service/usun")
    assert odmowa.status_code == 403
    assert baza.automat("systemd:obcy.service") is not None

    odp = klient.post("/api/automat/systemd:kopia.service/usun")
    assert odp.status_code == 200
    assert not t_plik.exists() and not s_plik.exists()
    assert {p.name for p in kopie.rglob("*") if p.is_file()} == {"kopia.timer", "kopia.service"}
    assert [a["id"] for a in klient.get("/api/stan").json()["automaty"]] == ["systemd:obcy.service"]


def test_S31_usun_launchd_i_windows_przez_api(baza: Baza, tmp_path: Path) -> None:
    agenci = tmp_path / "LaunchAgents"
    agenci.mkdir()
    plist = agenci / "pl.kopia.plist"
    plist.write_bytes(plistlib.dumps({"Label": "pl.kopia", "ProgramArguments": ["/bin/true"]}))
    kopie_mac = tmp_path / "kopie-launchd"
    kopie_win = tmp_path / "kopie-harmonogram"

    sys_mac = UdawanePolecenia({("launchctl", "bootout", "gui/501/pl.kopia"): OK})
    sys_win = UdawanePolecenia(
        {
            ("schtasks", "/query", "/tn", "\\Zadanie", "/xml"): WynikPolecenia(0, "<Task/>", ""),
            ("schtasks", "/delete", "/tn", "\\Zadanie", "/f"): OK,
        }
    )
    _dodaj(baza, id_="launchd:pl.kopia", zrodlo="launchd", wstrzymany=True)
    _dodaj(baza, id_="harmonogram:\\Zadanie", zrodlo="harmonogram", wstrzymany=True)
    klient = _klient(
        baza,
        {
            "launchd": SterownikLaunchd(
                sys_mac, katalog=agenci, uid=501, zegar=StalyZegar(TERAZ), katalog_kopii=kopie_mac
            ),
            "harmonogram": SterownikWindows(
                sys_win, zegar=StalyZegar(TERAZ), katalog_kopii=kopie_win
            ),
        },
    )

    assert klient.post("/api/automat/launchd:pl.kopia/usun").status_code == 200
    assert not plist.exists() and list(kopie_mac.glob("*.plist"))
    assert klient.post("/api/automat/harmonogram:%5CZadanie/usun").status_code == 200
    assert list(kopie_win.glob("*.xml"))
    assert klient.get("/api/stan").json()["automaty"] == []


@pytest.mark.parametrize(
    ("id_", "zrodlo", "rodzaj", "oczekiwany"),
    [
        ("cron:1", "cron", "porowy", "crontaba"),
        ("systemd:kopia.service", "systemd", "porowy", "kopia.timer"),
        ("systemd:bot.service", "systemd", "ciagly", "bot.service"),
        ("launchd:pl.kopia", "launchd", "porowy", "plist"),
        ("harmonogram:\\Kopia", "harmonogram", "porowy", "\\Kopia"),
        ("pulsator:p1", "pulsator", "porowy", "pulsator:p1"),
    ],
)
def test_S7_szczegoly_przycisk_usun_i_lista_co_zniknie(
    baza: Baza, id_: str, zrodlo: Zrodlo, rodzaj: Rodzaj, oczekiwany: str
) -> None:
    """Szczegóły pokazują przycisk »usun« tylko przy wstrzymanym i dokładną listę do_usuniecia."""
    _dodaj(baza, id_=id_, zrodlo=zrodlo, wstrzymany=False, rodzaj=rodzaj)
    klient = _klient(baza)
    aktywny = klient.get(f"/api/automat/{id_.replace(chr(92), '%5C')}").json()
    assert aktywny["przyciski"]["usun"] is False

    baza.ustaw_wstrzymany(id_, True)
    wstrzymany = klient.get(f"/api/automat/{id_.replace(chr(92), '%5C')}").json()
    assert wstrzymany["przyciski"]["usun"] is True
    assert any(oczekiwany in pozycja for pozycja in wstrzymany["do_usuniecia"])
