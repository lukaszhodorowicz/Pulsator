"""Cała ścieżka cron → zbieracz → /api/stan: spóźnienie względem odczytu i czas obiegu (S18, S9)."""

import getpass
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.panel import domyslne_zrodla, utworz_aplikacje
from pulsator.system import WynikPolecenia
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from tests.conftest import nowy_dostep, zaloguj

UZYTKOWNIK = getpass.getuser()
ODCZYT = datetime(2026, 12, 6, 12, 0, 10, tzinfo=UTC)
MIN = timedelta(minutes=1)


def polecenie(i: int) -> str:
    return f"/home/jan/bin/zadanie{i}.sh"


def wiersz(t: datetime, cmd: str) -> str:
    return f"{t.isoformat()} h CRON[1]: ({UZYTKOWNIK}) CMD ({cmd})"


@dataclass
class UdawanyCron:
    """Udawany system z crontabem i dziennikiem, który odpowiada na każde `--since`."""

    crontab: str
    wiersze: list[tuple[datetime, str]] = field(default_factory=list)
    wywolania: list[list[str]] = field(default_factory=list)
    dziennik_dziala: bool = True

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        self.wywolania.append(list(polecenie))
        if polecenie[:2] == ["crontab", "-l"]:
            return WynikPolecenia(0, self.crontab, "")
        if polecenie[0] == "journalctl" and not self.dziennik_dziala:
            return WynikPolecenia(1, "", "journal niedostępny")
        if polecenie[0] == "journalctl" and "--since" in polecenie:
            od = datetime.fromtimestamp(int(polecenie[polecenie.index("--since") + 1][1:]), UTC)
            tekst = "\n".join(w for t, w in self.wiersze if t >= od)
            return WynikPolecenia(0, tekst + "\n", "")
        if polecenie[0] == "journalctl" and "--until" in polecenie:
            return WynikPolecenia(0, self.wiersze[0][1] + "\n" if self.wiersze else "", "")
        return WynikPolecenia(127, "", "nieznane polecenie")

    def dopisz(self, cmd: str, od: datetime, do: datetime) -> None:
        t = od.replace(second=0, microsecond=0)
        while t < do:
            self.wiersze.append((t, wiersz(t, cmd)))
            t += MIN
        self.wiersze.sort()

    def odczyty_dziennika(self) -> list[list[str]]:
        return [w for w in self.wywolania if w[0] == "journalctl" and "--since" in w]


def stan_api(baza: Baza, teraz: datetime, system: UdawanyCron) -> dict[str, Any]:
    """Stan automatów z /api/stan panelu oglądanego o `teraz`."""
    zegar = StalyZegar(teraz)
    app = utworz_aplikacje(
        baza=baza,
        zegar=zegar,
        zrodla=domyslne_zrodla(zegar, system),
        polecenia=system,
        dostep=nowy_dostep(zegar),
    )
    klient = zaloguj(TestClient(app))
    return {a["nazwa"]: a for a in klient.get("/api/stan").json()["automaty"]}


def test_S18_ostatni_start_70_s_przed_odczytem_to_nie_spoznienie_mimo_poznego_ogladania(
    baza: Baza,
) -> None:
    """S18: automat co minutę ruszył 70 s przed odczytem; panel oglądany 5 minut później
    (obieg trwa, następny jeszcze nie przyszedł) nie pokazuje spóźnienia."""
    system = UdawanyCron(f"* * * * * {polecenie(1)}  # notatki\n")
    system.dopisz(polecenie(1), ODCZYT - 2 * timedelta(hours=1), ODCZYT - timedelta(seconds=69))
    zegar = StalyZegar(ODCZYT)
    zbierz(baza, domyslne_zrodla(zegar, system)(), ODCZYT)

    notatki = stan_api(baza, ODCZYT + 5 * MIN, system)["notatki"]

    assert notatki["ostatni"]["t"] == "2026-12-06T11:59:00+00:00"
    assert notatki["stan"] == "bez_wyniku"


def test_S18_brak_startu_3_minuty_po_terminie_przed_odczytem_to_spoznienie(baza: Baza) -> None:
    """S18: ostatni start 11:56, termin 11:57 minął ponad 2 minuty przed odczytem 12:00:10."""
    system = UdawanyCron(f"* * * * * {polecenie(1)}  # notatki\n")
    system.dopisz(
        polecenie(1), ODCZYT - timedelta(hours=1), datetime(2026, 12, 6, 11, 57, tzinfo=UTC)
    )
    zegar = StalyZegar(ODCZYT)
    zbierz(baza, domyslne_zrodla(zegar, system)(), ODCZYT)

    assert stan_api(baza, ODCZYT, system)["notatki"]["stan"] == "spozniony"
    assert stan_api(baza, ODCZYT + 10 * MIN, system)["notatki"]["stan"] == "spozniony"


def test_S18_kolejny_obieg_czyta_dziennik_tylko_od_ostatniego_odczytu(baza: Baza) -> None:
    """S18: jeden odczyt dziennika na obieg; drugi obieg nie przegląda znów 30 dni historii."""
    crontab = "".join(f"* * * * * {polecenie(i)}\n" for i in range(3))
    system = UdawanyCron(crontab)
    for i in range(3):
        system.dopisz(polecenie(i), ODCZYT - timedelta(days=2), ODCZYT)
    zegar = StalyZegar(ODCZYT)
    zrodla = domyslne_zrodla(zegar, system)
    zbierz(baza, zrodla(), ODCZYT)
    assert len(system.odczyty_dziennika()) == 1

    for i in range(3):
        system.dopisz(polecenie(i), ODCZYT, ODCZYT + 2 * MIN)
    zegar.chwila = ODCZYT + 2 * MIN
    raport = zbierz(baza, zrodla(), zegar.chwila)

    (pierwszy, drugi) = system.odczyty_dziennika()
    od = datetime.fromtimestamp(int(drugi[drugi.index("--since") + 1][1:]), UTC)
    assert od >= ODCZYT - 10 * MIN
    assert raport.przebiegi == 6


def test_S18_nieudany_odczyt_dziennika_nie_przesuwa_chwili_odczytu(baza: Baza) -> None:
    """S18: gdy journal nie odpowiada, spóźnienie liczę dalej od ostatniego udanego odczytu,
    a następny udany odczyt dobiera starty z przerwy."""
    system = UdawanyCron(f"* * * * * {polecenie(1)}  # notatki\n")
    system.dopisz(polecenie(1), ODCZYT - timedelta(hours=1), ODCZYT)
    zegar = StalyZegar(ODCZYT)
    zrodla = domyslne_zrodla(zegar, system)
    zbierz(baza, zrodla(), ODCZYT)

    system.dopisz(polecenie(1), ODCZYT, ODCZYT + 10 * MIN)
    system.dziennik_dziala = False
    zegar.chwila = ODCZYT + 10 * MIN
    zbierz(baza, zrodla(), zegar.chwila)
    assert stan_api(baza, zegar.chwila, system)["notatki"]["stan"] == "bez_wyniku"

    system.dziennik_dziala = True
    raport = zbierz(baza, zrodla(), zegar.chwila)
    assert raport.przebiegi == 10
    assert (
        stan_api(baza, zegar.chwila, system)["notatki"]["ostatni"]["t"]
        == "2026-12-06T12:10:00+00:00"
    )


def test_S9_pierwszy_obieg_21_wpisow_z_30_dni_ponizej_15_s(baza: Baza) -> None:
    """S9: 21 wpisów co minutę i 30 dni dziennika; pierwszy obieg zbieracza krócej niż 15 s."""
    crontab = "".join(f"* * * * * {polecenie(i)}\n" for i in range(21))
    system = UdawanyCron(crontab)
    for i in range(21):
        system.dopisz(polecenie(i), ODCZYT - timedelta(days=30), ODCZYT)
    zegar = StalyZegar(ODCZYT)

    start = time.perf_counter()
    raport = zbierz(baza, domyslne_zrodla(zegar, system)(), ODCZYT)
    czas = time.perf_counter() - start

    assert raport.przebiegi > 21 * 30 * 24 * 60 - 21 * 2
    assert czas < 15, f"pierwszy obieg trwał {czas:.1f} s"
