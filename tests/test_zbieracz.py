"""Testy zbieracza z udawanym źródłem i stałym zegarem: automaty, przebiegi, terminy, historia."""

import time
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg, StanUslugi
from pulsator.panel import utworz_aplikacje
from pulsator.system import UdawanePolecenia
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla import UdawaneZrodlo, ZrodloAutomatow
from tests.conftest import TERAZ, nowy_dostep, zaloguj


def automat(id_: str = "a1", **pola: Any) -> Automat:
    pola = {"nazwa": id_, **pola}
    return Automat(id=id_, maszyna="m", zrodlo="cron", polecenie="p", **pola)


def test_nowy_automat_trafia_do_bazy_S9(baza: Baza) -> None:
    """S9: automat założony w terminalu pojawia się w bazie bez rejestrowania."""
    raport = zbierz(baza, {"cron": UdawaneZrodlo([automat()])}, TERAZ)
    assert [a.id for a in baza.automaty()] == ["a1"]
    assert raport.nowe == 1


def _automat_pulsatora(baza: Baza) -> Automat:
    a = Automat(
        id="pulsator:abc",
        maszyna="m",
        zrodlo="pulsator",
        nazwa="inbox",
        polecenie="pulsator uruchom pulsator:abc",
        skill="inbox",
    )
    baza.zapisz_automat(a)
    return a


def test_S30_wpis_crona_automatu_pulsatora_nie_zmienia_zrodla(baza: Baza) -> None:
    """Wpis zapisany przez HarmonogramCron zostaje automatem Pulsatora, a nie cudzym cronem."""
    wlasny = _automat_pulsatora(baza)
    termin = TERAZ + timedelta(hours=1)
    wpis = replace(automat("pulsator:abc"), polecenie="pulsator uruchom pulsator:abc")
    zrodlo = UdawaneZrodlo([wpis], lista_terminow={"pulsator:abc": [termin]})
    raport = zbierz(baza, {"cron": zrodlo}, TERAZ)
    assert baza.automaty() == [wlasny]
    assert (raport.nowe, raport.zmienione) == (0, 0)
    assert baza.terminy("pulsator:abc", TERAZ, TERAZ + timedelta(days=1)) == [termin]


def test_S30_wpis_launchd_automatu_pulsatora_nie_jest_drugim_automatem(baza: Baza) -> None:
    """Zadanie launchd albo Windows z `pulsator uruchom pulsator:<id>` nie daje duplikatu."""
    wlasny = _automat_pulsatora(baza)
    wpis = Automat(
        id="launchd:pl.pulsator.abc",
        maszyna="m",
        zrodlo="launchd",
        nazwa="pl.pulsator.abc",
        polecenie="/usr/local/bin/pulsator uruchom pulsator:abc",
    )
    zbierz(baza, {"launchd": UdawaneZrodlo([wpis])}, TERAZ)
    assert baza.automaty() == [wlasny]


def test_zmieniony_automat_zachowuje_ustawienia_uzytkownika(baza: Baza) -> None:
    baza.zapisz_automat(automat(nazwa="stara", grupa="Poczta", schowany=True))
    raport = zbierz(baza, {"cron": UdawaneZrodlo([automat(nazwa="nowa")])}, TERAZ)
    (a,) = baza.automaty()
    assert (a.nazwa, a.grupa, a.schowany) == ("nowa", "Poczta", True)
    assert raport.zmienione == 1


def test_niezmieniony_automat_nie_liczy_sie_jako_zmiana(baza: Baza) -> None:
    zrodla = {"cron": UdawaneZrodlo([automat()])}
    zbierz(baza, zrodla, TERAZ)
    raport = zbierz(baza, zrodla, TERAZ)
    assert (raport.nowe, raport.zmienione, raport.znikniete) == (0, 0, 0)


def test_zniknietego_automatu_nie_ma_w_bazie_razem_z_przebiegami(baza: Baza) -> None:
    baza.zapisz_automat(automat("stary"))
    baza.dodaj_przebieg(Przebieg(automat_id="stary", start=TERAZ, wynik="udany"))
    baza.zapisz_automat(Automat(id="s1", maszyna="m", zrodlo="systemd", nazwa="s", polecenie="p"))
    raport = zbierz(baza, {"cron": UdawaneZrodlo([automat()])}, TERAZ)
    assert sorted(a.id for a in baza.automaty()) == ["a1", "s1"]
    assert baza.przebiegi("stary") == []
    assert raport.znikniete == 1


def test_niedostepne_zrodlo_nie_rusza_bazy(baza: Baza) -> None:
    baza.zapisz_automat(automat("stary"))
    zrodlo = UdawaneZrodlo([automat()], czy_dostepne=False)
    zbierz(baza, {"cron": zrodlo}, TERAZ)
    assert [a.id for a in baza.automaty()] == ["stary"]


def test_zepsute_zrodlo_nie_zatrzymuje_innych(baza: Baza) -> None:
    class Zepsute(UdawaneZrodlo):
        def automaty(self) -> list[Automat]:
            raise RuntimeError("awaria")

    s1 = Automat(id="s1", maszyna="m", zrodlo="systemd", nazwa="s", polecenie="p")
    zbierz(baza, {"cron": Zepsute(), "systemd": UdawaneZrodlo([s1])}, TERAZ)
    assert [a.id for a in baza.automaty()] == ["s1"]


def test_przebiegi_bez_duplikatow(baza: Baza) -> None:
    p = Przebieg(automat_id="a1", start=TERAZ - timedelta(hours=1), wynik="ruszyl")
    zrodla = {"cron": UdawaneZrodlo([automat()], {"a1": [p]})}
    assert zbierz(baza, zrodla, TERAZ).przebiegi == 1
    assert zbierz(baza, zrodla, TERAZ).przebiegi == 0
    assert len(baza.przebiegi("a1")) == 1


def test_przebieg_z_tym_samym_startem_dostaje_wynik(baza: Baza) -> None:
    start = TERAZ - timedelta(minutes=5)
    zrodlo = UdawaneZrodlo([automat()], {"a1": [Przebieg("a1", start, "ruszyl")]})
    zbierz(baza, {"cron": zrodlo}, TERAZ)
    zrodlo.lista_przebiegow["a1"] = [Przebieg("a1", start, "udany", kod=0, czas_s=3.0)]
    zbierz(baza, {"cron": zrodlo}, TERAZ)
    (p,) = baza.przebiegi("a1")
    assert (p.wynik, p.kod, p.czas_s) == ("udany", 0, 3.0)


def test_kolejny_obieg_pyta_od_ostatniego_startu(baza: Baza) -> None:
    start = TERAZ - timedelta(hours=2)
    zrodlo = UdawaneZrodlo([automat()], {"a1": [Przebieg("a1", start, "ruszyl")]})
    zbierz(baza, {"cron": zrodlo}, TERAZ)
    zbierz(baza, {"cron": zrodlo}, TERAZ)
    assert zrodlo.zapytania == [("a1", TERAZ - timedelta(days=30)), ("a1", start)]


def test_czyszczenie_przebiegow_starszych_niz_30_dni(baza: Baza) -> None:
    baza.zapisz_automat(automat())
    granica = TERAZ - timedelta(days=30)
    baza.dodaj_przebieg(Przebieg("a1", granica - timedelta(seconds=1), "udany"))
    baza.dodaj_przebieg(Przebieg("a1", granica, "udany"))
    raport = zbierz(baza, {"cron": UdawaneZrodlo([automat()])}, TERAZ)
    assert [p.start for p in baza.przebiegi("a1")] == [granica]
    assert raport.usuniete_przebiegi == 1


def test_zrodlo_nie_wnosi_przebiegow_starszych_niz_30_dni(baza: Baza) -> None:
    stary = Przebieg("a1", TERAZ - timedelta(days=31), "udany")
    zbierz(baza, {"cron": UdawaneZrodlo([automat()], {"a1": [stary]})}, TERAZ)
    assert baza.przebiegi("a1") == []


def test_czyszczenie_dziala_przy_niedostepnym_zrodle(baza: Baza) -> None:
    baza.zapisz_automat(automat())
    baza.dodaj_przebieg(Przebieg("a1", TERAZ - timedelta(days=40), "udany"))
    zbierz(baza, {"cron": UdawaneZrodlo(czy_dostepne=False)}, TERAZ)
    assert baza.przebiegi("a1") == []


def test_terminy_przyszle_odswiezane_minione_zostaja(baza: Baza) -> None:
    minal, stary, nowy = (TERAZ + timedelta(minutes=m) for m in (-30, 30, 45))
    zrodlo = UdawaneZrodlo([automat()], lista_terminow={"a1": [minal, stary]})
    zbierz(baza, {"cron": zrodlo}, TERAZ)
    zrodlo.lista_terminow["a1"] = [nowy]
    zbierz(baza, {"cron": zrodlo}, TERAZ)
    assert baza.terminy("a1", TERAZ - timedelta(days=1), TERAZ + timedelta(days=1)) == [minal, nowy]


def test_stan_uslugi_ciaglej_zapisany_S13(baza: Baza) -> None:
    """S13: zbieracz przenosi stan usługi bez pory i od kiedy chodzi."""
    u = automat("u1", rodzaj="ciagly")
    stan = StanUslugi("chodzi", TERAZ - timedelta(hours=3), 2)
    zbierz(baza, {"systemd": UdawaneZrodlo([u], stany_uslug={"u1": stan})}, TERAZ)
    assert baza.stan_uslugi("u1") == stan


def test_zrodlo_bez_metody_terminy_uzywa_nastepny(baza: Baza) -> None:
    """Źródło z samym podstawowym interfejsem ZrodloAutomatow (np. launchd, Windows) działa."""

    class ProsteZrodlo:
        def __init__(self, lista: list[Automat], nastepne: dict[str, datetime]) -> None:
            self._lista = lista
            self._nastepne = nastepne

        def automaty(self) -> list[Automat]:
            return list(self._lista)

        def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]:
            return []

        def nastepny(self, automat: Automat) -> datetime | None:
            return self._nastepne.get(automat.id)

        def dostepne(self) -> bool:
            return True

    w_oknie = TERAZ + timedelta(hours=2)
    za_oknem = TERAZ + timedelta(hours=20)
    a1, a2, a3 = automat("a1"), automat("a2"), automat("a3")
    zrodlo: ZrodloAutomatow = ProsteZrodlo([a1, a2, a3], {"a1": w_oknie, "a2": za_oknem})
    zbierz(baza, {"cron": zrodlo}, TERAZ)
    okno_do = TERAZ + timedelta(days=2)
    assert baza.terminy("a1", TERAZ, okno_do) == [w_oknie]
    assert baza.terminy("a2", TERAZ, okno_do) == [za_oknem]
    assert baza.terminy("a3", TERAZ, okno_do) == []


def test_panel_zbiera_w_tle_po_starcie(baza: Baza) -> None:
    zrodlo = UdawaneZrodlo([automat()], {"a1": [Przebieg("a1", TERAZ, "udany")]})
    aplikacja = utworz_aplikacje(
        baza,
        StalyZegar(TERAZ),
        lambda: {"cron": zrodlo},
        polecenia=UdawanePolecenia(),
        dostep=nowy_dostep(),
        program="/opt/pulsator/bin/pulsator",
    )
    with zaloguj(TestClient(aplikacja)) as klient:
        for _ in range(200):
            if baza.przebiegi("a1"):
                break
            time.sleep(0.01)
        (a,) = klient.get("/api/stan").json()["automaty"]
    assert a["stan"] == "dziala"
