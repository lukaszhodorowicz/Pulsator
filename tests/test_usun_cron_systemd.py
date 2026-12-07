"""Testy usuwania automatu crona i systemd na udawanym systemie: kopia przed zmianą, 403."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from pulsator.model import Automat, Rodzaj, Zrodlo
from pulsator.sterowanie import BladSterowania
from pulsator.sterowanie.cron import DOPISEK, SterownikCron
from pulsator.sterowanie.systemd import SterownikSystemd
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron
from tests.conftest import TERAZ

OK = WynikPolecenia(0, "", "")
SC = ["systemctl", "--user"]
TIMERY = [*SC, "list-timers", "--all", "-o", "json"]
WIERSZ_KOPII = "30 2 * * * /home/u/kopia.sh # Nocna kopia"
WIERSZ_POCZTY = "*/5 * * * * python3 /home/u/wysylka.py"


class SzpiegPolecen(UdawanePolecenia):
    """UdawanePolecenia, które wywołują sprawdzacz przed wykonaniem wskazanego polecenia."""

    def __init__(
        self,
        wyniki: dict[tuple[str, ...], WynikPolecenia] | None = None,
        przed: Callable[[list[str]], None] | None = None,
    ) -> None:
        super().__init__(wyniki or {})
        self._przed = przed

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        if self._przed is not None:
            self._przed(list(polecenie))
        return super().uruchom(polecenie, kodowanie, limit_s, wejscie)


def _automat(id_: str, zrodlo: Zrodlo, rodzaj: Rodzaj = "porowy") -> Automat:
    return Automat(
        id=id_,
        maszyna="m",
        zrodlo=zrodlo,
        nazwa=id_,
        polecenie="p",
        rodzaj=rodzaj,
        wstrzymany=True,
    )


def _automat_crona(wiersz: str) -> Automat:
    system = UdawanePolecenia({("crontab", "-l"): WynikPolecenia(0, wiersz + "\n", "")})
    return ZrodloCron(system, StalyZegar(TERAZ), maszyna="m", uzytkownik="u").automaty()[0]


def test_S31_cron_usun_tworzy_kopie_przed_zmiana_i_usuwa_jeden_wiersz(tmp_path: Path) -> None:
    """Cron: najpierw kopia crontaba, potem usunięcie tylko tego jednego wiersza."""
    automat = _automat_crona(WIERSZ_KOPII)
    stary = f"MAILTO=u\n# moj komentarz\n#{WIERSZ_KOPII}{DOPISEK}\n{WIERSZ_POCZTY}\n"
    plik_nowy = tmp_path / "crontab-nowy.txt"
    kopia_istniala: list[bool] = []

    def sprawdz_kopie(polecenie: list[str]) -> None:
        if polecenie == ["crontab", str(plik_nowy)]:
            kopie = list(tmp_path.glob("crontab-2026*.txt"))
            kopia_istniala.append(bool(kopie) and kopie[0].read_text(encoding="utf-8") == stary)

    system = SzpiegPolecen(
        {("crontab", "-l"): WynikPolecenia(0, stary, ""), ("crontab", str(plik_nowy)): OK},
        przed=sprawdz_kopie,
    )
    sterownik = SterownikCron(
        system, StalyZegar(TERAZ), katalog_kopii=tmp_path, python="/opt/py", uzytkownik="u"
    )
    sterownik.usun(automat)

    assert kopia_istniala == [True]
    assert plik_nowy.read_text(encoding="utf-8") == f"MAILTO=u\n# moj komentarz\n{WIERSZ_POCZTY}\n"


def test_cron_usun_sledzony_wstrzymany_wiersz(tmp_path: Path) -> None:
    """Cron: usunięcie działa też dla śledzonego i wstrzymanego wpisu z nakładką."""
    wiersz = "30 2 * * * /opt/venv/bin/pulsator uruchom cron:abc123def456 # Nocna kopia"
    stary = f"#{wiersz}{DOPISEK}\n{WIERSZ_POCZTY}\n"
    plik_nowy = tmp_path / "crontab-nowy.txt"
    system = UdawanePolecenia(
        {("crontab", "-l"): WynikPolecenia(0, stary, ""), ("crontab", str(plik_nowy)): OK}
    )
    sterownik = SterownikCron(
        system, StalyZegar(TERAZ), katalog_kopii=tmp_path, python="/opt/py", uzytkownik="u"
    )
    sterownik.usun(_automat("cron:abc123def456", "cron"))
    assert plik_nowy.read_text(encoding="utf-8") == f"{WIERSZ_POCZTY}\n"


def test_cron_usun_nieznanego_wpisu_nie_tworzy_kopii_ani_nie_zapisuje(tmp_path: Path) -> None:
    stary = f"{WIERSZ_POCZTY}\n"
    system = UdawanePolecenia({("crontab", "-l"): WynikPolecenia(0, stary, "")})
    sterownik = SterownikCron(
        system, StalyZegar(TERAZ), katalog_kopii=tmp_path, python="/opt/py", uzytkownik="u"
    )
    with pytest.raises(BladSterowania):
        sterownik.usun(_automat("cron:brak", "cron"))
    assert list(tmp_path.iterdir()) == []
    assert system.wywolania == [["crontab", "-l"]]


def test_S31_systemd_usun_timer_i_usluga_kopia_przed_zmiana_i_daemon_reload(
    tmp_path: Path,
) -> None:
    """Systemd: kopia przed zmianą, stop/disable timera i usługi, przeniesienie, daemon-reload."""
    jednostki = tmp_path / "jednostki"
    kopie = tmp_path / "kopie-systemd"
    jednostki.mkdir()
    plik_timera = jednostki / "noc.timer"
    plik_uslugi = jednostki / "kopia.service"
    plik_inny = jednostki / "inny.service"
    plik_timera.write_text("[Timer]\nOnCalendar=daily\n", encoding="utf-8")
    plik_uslugi.write_text("[Service]\nExecStart=/bin/true\n", encoding="utf-8")
    plik_inny.write_text("[Service]\nExecStart=/bin/echo ok\n", encoding="utf-8")

    kopia_przed_zmiana: list[bool] = []

    def sprawdz_przed(polecenie: list[str]) -> None:
        if polecenie[:3] == [*SC, "stop"]:
            skopiowane = {p.name for p in kopie.rglob("*") if p.is_file()}
            kopia_przed_zmiana.append(skopiowane == {"noc.timer", "kopia.service"})

    timery = json.dumps([{"unit": "noc.timer", "activates": "kopia.service"}])
    system = SzpiegPolecen(
        {
            tuple(TIMERY): WynikPolecenia(0, timery, ""),
            (*SC, "show", "-p", "FragmentPath", "noc.timer"): WynikPolecenia(
                0, f"FragmentPath={plik_timera}\n", ""
            ),
            (*SC, "show", "-p", "FragmentPath", "kopia.service"): WynikPolecenia(
                0, f"FragmentPath={plik_uslugi}\n", ""
            ),
            (*SC, "stop", "noc.timer"): OK,
            (*SC, "disable", "noc.timer"): OK,
            (*SC, "stop", "kopia.service"): OK,
            (*SC, "disable", "kopia.service"): OK,
            (*SC, "daemon-reload"): OK,
        },
        przed=sprawdz_przed,
    )
    sterownik = SterownikSystemd(
        system, zegar=StalyZegar(TERAZ), katalog_kopii=kopie, katalog_jednostek=jednostki
    )
    sterownik.usun(_automat("systemd:kopia.service", "systemd"))

    assert kopia_przed_zmiana == [True, True]
    assert not plik_timera.exists()
    assert not plik_uslugi.exists()
    assert plik_inny.exists()
    zapisane = {p.name: p.read_text(encoding="utf-8") for p in kopie.rglob("*") if p.is_file()}
    assert zapisane == {
        "noc.timer": "[Timer]\nOnCalendar=daily\n",
        "kopia.service": "[Service]\nExecStart=/bin/true\n",
    }
    akcje = [w for w in system.wywolania if w[2] in ("stop", "disable", "daemon-reload")]
    assert akcje == [
        [*SC, "stop", "noc.timer"],
        [*SC, "disable", "noc.timer"],
        [*SC, "stop", "kopia.service"],
        [*SC, "disable", "kopia.service"],
        [*SC, "daemon-reload"],
    ]


def test_systemd_usun_usluga_ciagla(tmp_path: Path) -> None:
    jednostki = tmp_path / "jednostki"
    kopie = tmp_path / "kopie-systemd"
    jednostki.mkdir()
    plik_uslugi = jednostki / "bot.service"
    plik_uslugi.write_text("[Service]\nExecStart=/bin/bot\n", encoding="utf-8")

    system = UdawanePolecenia(
        {
            (*SC, "show", "-p", "FragmentPath", "bot.service"): WynikPolecenia(
                0, f"FragmentPath={plik_uslugi}\n", ""
            ),
            (*SC, "stop", "bot.service"): OK,
            (*SC, "disable", "bot.service"): OK,
            (*SC, "daemon-reload"): OK,
        }
    )
    sterownik = SterownikSystemd(
        system, zegar=StalyZegar(TERAZ), katalog_kopii=kopie, katalog_jednostek=jednostki
    )
    sterownik.usun(_automat("systemd:bot.service", "systemd", rodzaj="ciagly"))

    assert not plik_uslugi.exists()
    assert [p.name for p in kopie.rglob("*") if p.is_file()] == ["bot.service"]
    assert system.wywolania[-3:] == [
        [*SC, "stop", "bot.service"],
        [*SC, "disable", "bot.service"],
        [*SC, "daemon-reload"],
    ]


def test_systemd_usun_jednostka_spoza_katalogu_uzytkownika_daje_403(tmp_path: Path) -> None:
    jednostki = tmp_path / "jednostki"
    kopie = tmp_path / "kopie-systemd"
    jednostki.mkdir()
    system = UdawanePolecenia(
        {
            tuple(TIMERY): WynikPolecenia(0, "[]", ""),
            (*SC, "show", "-p", "FragmentPath", "systemowa.timer"): WynikPolecenia(
                0, "FragmentPath=/usr/lib/systemd/user/systemowa.timer\n", ""
            ),
            (*SC, "show", "-p", "FragmentPath", "systemowa.service"): WynikPolecenia(
                0, "FragmentPath=/usr/lib/systemd/user/systemowa.service\n", ""
            ),
        }
    )
    sterownik = SterownikSystemd(
        system, zegar=StalyZegar(TERAZ), katalog_kopii=kopie, katalog_jednostek=jednostki
    )
    with pytest.raises(BladSterowania) as blad:
        sterownik.usun(_automat("systemd:systemowa.service", "systemd"))
    assert blad.value.kod_http == 403
    assert not kopie.exists()
    assert all(w[2] not in ("stop", "disable", "daemon-reload") for w in system.wywolania)


def test_systemd_usun_dowiazanie_poza_katalog_uzytkownika_daje_403(tmp_path: Path) -> None:
    jednostki = tmp_path / "jednostki"
    obcy_katalog = tmp_path / "obcy"
    kopie = tmp_path / "kopie-systemd"
    jednostki.mkdir()
    obcy_katalog.mkdir()
    obcy_plik = obcy_katalog / "obcy.service"
    obcy_plik.write_text("[Service]\n", encoding="utf-8")
    dowiazanie = jednostki / "obcy.service"
    dowiazanie.symlink_to(obcy_plik)

    system = UdawanePolecenia(
        {
            (*SC, "show", "-p", "FragmentPath", "obcy.service"): WynikPolecenia(
                0, f"FragmentPath={dowiazanie}\n", ""
            ),
        }
    )
    sterownik = SterownikSystemd(
        system, zegar=StalyZegar(TERAZ), katalog_kopii=kopie, katalog_jednostek=jednostki
    )
    with pytest.raises(BladSterowania) as blad:
        sterownik.usun(_automat("systemd:obcy.service", "systemd", rodzaj="ciagly"))
    assert blad.value.kod_http == 403
    assert obcy_plik.exists() and dowiazanie.is_symlink()
